"""Instrument API requests and SQLite without exporting request bodies or SQL values."""

import logging
import re
import sqlite3
from time import perf_counter
from urllib.parse import urlsplit

from opentelemetry import context, propagate
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.trace import SpanKind, Status, StatusCode

FIXED_ROUTES = {
    '/api/health', '/api/auth/login', '/api/auth/logout', '/api/auth/me',
    '/api/users', '/api/products',
}
ITEM_ROUTE = re.compile(r'(/api/(?:users|products))/[0-9]+')
HTTP_METHODS = {'GET', 'POST', 'PUT', 'DELETE', 'HEAD', 'OPTIONS', 'PATCH'}


def route_template(path):
    if path in FIXED_ROUTES:
        return path
    match = ITEM_ROUTE.fullmatch(path)
    return match[1] + '/{id}' if match else '/api/{unmatched}'


def connection_factory(tracer):
    class TracedConnection(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            operation = sql.lstrip().split(None, 1)[0].upper()
            attributes = {'db.system.name': 'sqlite', 'db.operation.name': operation}
            with tracer.start_as_current_span(
                f'SQLite {operation}', kind=SpanKind.CLIENT, attributes=attributes,
                record_exception=False, set_status_on_exception=False,
            ) as span:
                try:
                    return super().execute(sql, parameters)
                except sqlite3.Error as error:
                    span.set_status(Status(StatusCode.ERROR))
                    span.set_attribute('error.type', type(error).__name__)
                    raise

    return TracedConnection


def instrument(app_factory, path, secure, endpoint, authorization):
    parsed = urlsplit(endpoint)
    if (parsed.scheme != 'https' or not parsed.hostname or parsed.username
            or parsed.query or parsed.fragment or not re.fullmatch(r'/api/[^/]+', parsed.path.rstrip('/'))):
        raise ValueError('INVENTARIO_OTLP_ENDPOINT debe ser la base HTTPS /api/organización.')
    base = endpoint.rstrip('/')
    resource = Resource.create({'service.name': 'inventario-api', 'deployment.environment.name': 'ec2'})
    headers = {'Authorization': authorization}
    traces = TracerProvider(resource=resource)
    traces.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(
        endpoint=base + '/v1/traces', headers=headers, timeout=5,
    )))
    tracer = traces.get_tracer('inventario')
    metrics = MeterProvider(resource=resource, metric_readers=[PeriodicExportingMetricReader(
        OTLPMetricExporter(endpoint=base + '/v1/metrics', headers=headers, timeout=5),
        export_interval_millis=15000, export_timeout_millis=6000,
    )])
    meter = metrics.get_meter('inventario')
    requests = meter.create_counter('inventario_http_requests', description='Peticiones HTTP por ruta y código')
    errors = meter.create_counter('inventario_http_errors', description='Respuestas HTTP 4xx y 5xx')
    duration = meter.create_histogram('inventario_http_duration', unit='s', description='Duración HTTP')
    logs = LoggerProvider(resource=resource)
    logs.add_log_record_processor(BatchLogRecordProcessor(OTLPLogExporter(
        endpoint=base + '/v1/logs', headers={**headers, 'stream-name': 'inventario_app'}, timeout=5,
    )))
    logger = logging.getLogger('inventario.telemetry')
    logger.setLevel(logging.INFO)
    logger.propagate = False
    logger.addHandler(LoggingHandler(level=logging.INFO, logger_provider=logs))

    app = app_factory(path, secure=secure, db_factory=connection_factory(tracer))

    def application(env, start_response):
        path_info = env['PATH_INFO']
        if not path_info.startswith('/api/'):
            return app(env, start_response)
        route = route_template(path_info)
        method = env['REQUEST_METHOD']
        method = method if method in HTTP_METHODS else '_OTHER'
        attributes = {'http.request.method': method, 'http.route': route}
        carrier = {key: env[var] for key, var in (
            ('traceparent', 'HTTP_TRACEPARENT'), ('tracestate', 'HTTP_TRACESTATE'),
        ) if var in env}
        parent = propagate.extract(carrier, context=context.Context())
        status = 500
        started = perf_counter()

        def capture_status(value, response_headers, exc_info=None):
            nonlocal status
            status = int(value.split()[0])
            return start_response(value, response_headers, exc_info)

        with tracer.start_as_current_span(
            f'{method} {route}', context=parent, kind=SpanKind.SERVER, attributes=attributes,
            record_exception=False, set_status_on_exception=False,
        ) as span:
            try:
                return app(env, capture_status)
            except Exception as error:
                kind = type(error).__name__
                span.set_attribute('error.type', kind)
                span.add_event('exception', {'exception.type': kind})
                logger.error('http.request.exception', extra={**attributes, 'exception.type': kind})
                raise
            finally:
                elapsed = perf_counter() - started
                dimensions = {**attributes, 'http.response.status_code': status}
                span.set_attributes(dimensions)
                if status >= 500:
                    span.set_status(Status(StatusCode.ERROR))
                requests.add(1, dimensions)
                duration.record(elapsed, dimensions)
                if status >= 400:
                    errors.add(1, dimensions)
                logger.log(logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO,
                           'http.request.completed',
                           extra={**dimensions, 'request.duration_ms': round(elapsed * 1000, 2)})

    return application
