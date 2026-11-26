'use strict'

const $ = (id) => document.getElementById(id)
const modules = {
  products: {
    title: 'Productos', singular: 'producto', description: 'Administra el catálogo, precios y existencias.',
    columns: ['Producto', 'SKU', 'Categoría', 'Precio', 'Stock'],
    searchFields: ['name', 'sku', 'category'],
  },
  users: {
    title: 'Usuarios', singular: 'usuario', description: 'Administra las cuentas y sus permisos de acceso.',
    columns: ['Nombre', 'Correo electrónico', 'Rol'],
    searchFields: ['name', 'email'],
  },
}
const roles = { admin: 'Administración', viewer: 'Consulta' }
const money = new Intl.NumberFormat('es-MX', { style: 'currency', currency: 'MXN' })
const number = new Intl.NumberFormat('es-MX')
let account
let section
let records = []
let loadVersion = 0
let editing
let deleting
let pending = false

async function api(path, method = 'GET', data) {
  const options = { method }
  if (data !== undefined) {
    options.headers = { 'Content-Type': 'application/json' }
    options.body = JSON.stringify(data)
  }
  const response = await fetch('/api/' + path, options)
  const body = await response.json()
  if (!response.ok) {
    if (response.status === 401 && account) showLogin('Tu sesión terminó. Ingresa nuevamente.')
    throw new Error(body.error)
  }
  return body
}

function message(id, value = '', error = false) {
  const node = $(id)
  node.textContent = value
  node.hidden = !value
  if (id === 'notice') node.classList.toggle('error', error)
}

function showLogin(error = '') {
  account = undefined
  loadVersion++
  $('editor').close()
  $('confirm').close()
  $('app-view').hidden = true
  $('login-view').hidden = false
  $('login-form').reset()
  $('login-form').elements.password.type = 'password'
  $('toggle-password').textContent = 'Mostrar'
  $('toggle-password').setAttribute('aria-pressed', 'false')
  message('login-error', error)
  $('login-form').elements.email.focus()
}

function updateAccount(user) {
  account = user
  $('account-name').textContent = user.name
  $('account-avatar').textContent = [...user.name][0].toUpperCase()
  $('account-role').textContent = roles[user.role]
  $('users-nav').hidden = user.role !== 'admin'
  $('add-record').hidden = user.role !== 'admin'
}

function showApp(user) {
  updateAccount(user)
  $('login-view').hidden = true
  $('app-view').hidden = false
  return load('products')
}

async function load(target, preserveSearch = false) {
  const version = ++loadVersion
  const config = modules[target]
  section = target
  if (!preserveSearch) $('search').value = ''
  for (const button of document.querySelectorAll('[data-section]')) {
    if (button.dataset.section === target) button.setAttribute('aria-current', 'page')
    else button.removeAttribute('aria-current')
  }
  $('page-title').textContent = config.title
  $('list-title').textContent = 'Lista de ' + config.title.toLowerCase()
  $('page-description').textContent = config.description
  $('add-record').textContent = '＋ ' + (target === 'products' ? 'Nuevo producto' : 'Nuevo usuario')
  message('notice')
  if (!preserveSearch) {
    records = []
    $('stats').replaceChildren()
    $('records').replaceChildren()
    $('result-count').textContent = 'Cargando…'
    $('empty').hidden = true
  }
  const columns = [...config.columns]
  if (account.role === 'admin') columns.push('Acciones')
  $('columns').replaceChildren(makeRow(columns, 'th'))
  try {
    const loaded = await api(target)
    if (version !== loadVersion) return false
    records = loaded
    renderStats()
    renderRows()
    return true
  } catch (error) {
    if (version === loadVersion) {
      if (!preserveSearch) $('result-count').textContent = ''
      message('notice', error.message, true)
    }
    return false
  }
}

function element(tag, value, className) {
  const node = document.createElement(tag)
  if (value !== undefined) node.textContent = value
  if (className) node.className = className
  return node
}

function makeRow(values, tag = 'td') {
  const row = element('tr')
  for (const value of values) {
    const cell = element(tag)
    cell.append(value)
    if (tag === 'th') cell.scope = 'col'
    row.append(cell)
  }
  return row
}

function renderStats() {
  const stats = section === 'products'
    ? [['Productos', records.length], ['Unidades en stock', records.reduce((sum, item) => sum + item.stock, 0)],
       ['Agotados', records.filter((item) => item.stock === 0).length]]
    : [['Usuarios', records.length], ['Administración', records.filter((item) => item.role === 'admin').length],
       ['Consulta', records.filter((item) => item.role === 'viewer').length]]
  $('stats').replaceChildren(...stats.map(([label, count]) => {
    const card = element('div', undefined, 'stat')
    card.append(element('p', label), element('strong', number.format(count)))
    return card
  }))
}

function action(label, item, callback, className = '') {
  const button = element('button', label, 'action ' + className)
  button.type = 'button'
  button.setAttribute('aria-label', label + ' ' + item.name)
  button.addEventListener('click', () => callback(item))
  return button
}

function renderRows() {
  if (!account || !section) return
  const query = $('search').value.trim().toLowerCase()
  const shown = records.filter((item) => modules[section].searchFields.some(
    (key) => item[key].toLowerCase().includes(query)))
  $('records').replaceChildren(...shown.map((item) => {
    const values = section === 'products'
      ? [item.name, item.sku, item.category, money.format(item.price_cents / 100),
         element('span', item.stock ? number.format(item.stock) : 'Agotado', item.stock ? 'badge' : 'badge warn')]
      : [item.name, item.email, element('span', roles[item.role], 'badge')]
    const row = makeRow(values)
    if (account.role === 'admin') {
      const actions = element('td', undefined, 'actions')
      actions.append(action('Editar', item, openEditor))
      if (section !== 'users' || item.id !== account.id) actions.append(action('Eliminar', item, openDelete, 'delete'))
      row.append(actions)
    }
    return row
  }))
  message('empty', shown.length ? '' : query ? 'No hay coincidencias.' : 'Todavía no hay registros.')
  $('result-count').textContent = number.format(shown.length) + (shown.length === 1 ? ' registro' : ' registros')
}

function openEditor(item) {
  editing = item
  const product = section === 'products'
  $('editor-title').textContent = item ? 'Editar ' + modules[section].singular : product ? 'Nuevo producto' : 'Nuevo usuario'
  $('editor-fields').replaceChildren($(product ? 'product-fields' : 'user-fields').content.cloneNode(true))
  const fields = $('editor-form').elements
  if (item) {
    for (const field of fields) {
      if (field.name in item) field.value = item[field.name]
    }
    if (product) fields.price.value = (item.price_cents / 100).toFixed(2)
  }
  if (!product) {
    fields.password.required = !item
    fields.role.disabled = item?.id === account.id
    $('password-hint').textContent = item ? 'Déjala vacía para conservar la actual.' : 'Mínimo 8 caracteres.'
  }
  message('editor-error')
  $('editor').showModal()
  fields.name.focus()
}

function openDelete(item) {
  deleting = item
  $('confirm-title').textContent = 'Eliminar ' + modules[section].singular
  $('confirm-description').textContent = '¿Quieres eliminar «' + item.name + '»? Esta acción es permanente.'
  message('delete-error')
  $('confirm').showModal()
}

function onSubmit(id, errorId, callback) {
  const form = $(id)
  form.addEventListener('submit', async (event) => {
    event.preventDefault()
    if (pending) return
    pending = true
    const button = form.querySelector('[type="submit"]')
    button.disabled = true
    message(errorId)
    try {
      await callback(Object.fromEntries(new FormData(form)))
    } catch (error) {
      message(errorId, error.message)
    } finally {
      pending = false
      button.disabled = false
    }
  })
}

onSubmit('login-form', 'login-error', async (data) => {
  const user = await api('auth/login', 'POST', data)
  await showApp(user)
})
onSubmit('editor-form', 'editor-error', async (data) => {
  const target = section
  if (target === 'products') data.stock = Number(data.stock)
  else if (editing?.id === account.id) data.role = account.role
  const ownAccount = target === 'users' && editing?.id === account.id
  const result = await api(target + (editing ? '/' + editing.id : ''), editing ? 'PUT' : 'POST', data)
  $('editor').close()
  if (ownAccount && data.password) {
    showLogin('Contraseña actualizada. Ingresa con tu nueva contraseña.')
    return
  }
  if (ownAccount) updateAccount(result)
  if (await load(target, true)) message('notice', 'Registro guardado.')
})
onSubmit('delete-form', 'delete-error', async () => {
  const target = section
  await api(target + '/' + deleting.id, 'DELETE')
  $('confirm').close()
  if (await load(target, true)) message('notice', 'Registro eliminado.')
})

for (const button of document.querySelectorAll('[data-close]')) {
  button.addEventListener('click', () => {
    if (!pending) button.closest('dialog').close()
  })
}
for (const dialog of document.querySelectorAll('dialog')) {
  dialog.addEventListener('cancel', (event) => {
    if (pending) event.preventDefault()
  })
}
for (const button of document.querySelectorAll('[data-section]')) {
  button.addEventListener('click', () => load(button.dataset.section))
}
$('search').addEventListener('input', renderRows)
$('add-record').addEventListener('click', () => openEditor())
$('toggle-password').addEventListener('click', () => {
  const button = $('toggle-password')
  const input = $('login-form').elements.password
  const visible = input.type === 'password'
  input.type = visible ? 'text' : 'password'
  button.textContent = visible ? 'Ocultar' : 'Mostrar'
  button.setAttribute('aria-pressed', String(visible))
})
$('logout').addEventListener('click', async () => {
  try {
    await api('auth/logout', 'POST')
    showLogin()
  } catch (error) {
    message('notice', error.message, true)
  }
})

api('auth/me').then(showApp).catch(() => showLogin())
