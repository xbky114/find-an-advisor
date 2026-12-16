// Only template literals are markup. Every interpolation from a record is text.
class Markup {
  constructor(value) { this.value = value }
}
function escape(value) {
  if (value instanceof Markup) return value.value
  if (Array.isArray(value)) return value.map(escape).join('')
  return String(value ?? '').replaceAll('&', '&amp;').replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;').replaceAll('"', '&quot;').replaceAll("'", '&#39;')
}
export function html(parts, ...args) {
  return new Markup(parts.reduce((s, p, i) => s + p + escape(args[i]), ''))
}
export function show(node, markup) { node.innerHTML = markup.value }

export let state = {}
export function replaceState(snapshot) { state = snapshot }
export const actions = {}
export const main = document.querySelector('main')
export const dialog = document.querySelector('dialog')
export const today = () => new Date().toLocaleDateString('sv-SE')
export const date = value => value ? new Date(value).toLocaleDateString('zh-CN') : ''
// Objects require a deliberate display format. Never concatenate all stored fields.
export const repr = value => Array.isArray(value) ? value.map(repr).filter(Boolean).join('、')
  : typeof value === 'object' ? '' : String(value ?? '')
export const split = text => text.split(/[，,、\n]/).map(s => s.trim()).filter(Boolean)
export const label = (dict, key) => Object.hasOwn(dict, key) ? dict[key] : key
const paths = {
  home: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  profile: 'M16 8a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21v-1a6 6 0 0 1 6-6h4a6 6 0 0 1 6 6v1',
  explore: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM16.5 7.5l-3 6-6 3 3-6z',
  faculty: 'M2 7 12 2l10 5v2H2zM5 12v6m4.7-6v6m4.6-6v6m4.7-6v6M2 21h20',
  mail: 'M4 4h16q2 0 2 2v12q0 2-2 2H4q-2 0-2-2V6q0-2 2-2ZM3 6l9 7 9-7',
  contacts: 'M5 4h14q2 0 2 2v13q0 2-2 2H5q-2 0-2-2V6q0-2 2-2ZM3 9h18M8 2v4m8-4v4m-8 7h3m2 0h3m-8 4h3',
  compare: 'M4 4h16q1 0 1 1v14q0 1-1 1H4q-1 0-1-1V5q0-1 1-1ZM12 4v16M3 10h18',
  refresh: 'M3 11a9 9 0 0 1 16-5l2 3m0-6v6h-6m6 4a9 9 0 0 1-16 5l-2-3m0 6v-6h6',
  plus: 'M12 5v14M5 12h14', close: 'M5 5l14 14M5 19 19 5', right:'M9 5l7 7-7 7',
  edit:'M3 21l5-1L21 7l-4-4L4 16zM14 6l4 4', arrow:'M4 12h16m-7-7 7 7-7 7',
  star:'M12 2l3 6.5 7 1-5 5 1.2 7-6.2-3.4-6.2 3.4 1.2-7-5-5 7-1z',
  external:'M14 3h7v7m0-7L10 14M10 5H4v15h15v-6', search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0ZM15 15l6 6',
}
export function icon(key) {
  return html`<svg class="icon" viewBox="0 0 24 24" aria-hidden="true"><path d="${paths[key]}"/></svg>`
}
export function link(url, text = url) {
  if (!url || !/^https?:\/\//i.test(url)) return html`${url || '—'}`
  return html`<a href="${url}" title="${url}" target="_blank" rel="noopener noreferrer">${text} ${icon('external')}</a>`
}
export function button(title, action, key = '', style = '', glyph = '') {
  return html`<button type="button" data-action="${action}" data-key="${key}" class="${style}">${glyph ? icon(glyph) : ''}${title}</button>`
}
export function heading(title, subtitle, controls) {
  return html`<header class="split"><div><h1>${title}</h1><p>${subtitle}</p></div><div class="row">${controls}</div></header>`
}
export function badge(title, style = '') { return html`<span class="badge ${style}">${title}</span>` }
export function empty(title, description, controls) {
  return html`<div class="empty"><h3>${title}</h3><p>${description}</p>${controls}</div>`
}
export function facts(obj, labels) {
  return html`<dl>${Object.entries(labels).map(([key, title]) =>
    repr(obj[key]) ? html`<div><dt>${title}</dt><dd>${repr(obj[key])}</dd></div>` : '')}</dl>`
}
export function options(items, selected) {
  return Object.entries(items).map(([key, text]) =>
    html`<option value="${key}" ${key === selected ? 'selected' : ''}>${text}</option>`)
}
export function fields(obj, definitions) {
  return definitions.map(([key, title, type, placeholder = '', required = false]) => {
    const value = obj[key] ?? ''
    const text = Array.isArray(value) ? value.map(repr).join('\n') : repr(value)
    const req = required ? 'required' : ''
    if (type === 'check') return html`<label class="check wide"><input type="checkbox" aria-label="${title}" name="${key}" ${value ? 'checked' : ''}>${title}</label>`
    const large = type === 'area' || type === 'lines'
    const input = large ?
      html`<textarea rows="${type === 'lines' ? 2 : 3}" aria-label="${title}" name="${key}" placeholder="${placeholder}" ${req}>${text}</textarea>` :
      typeof type === 'object' ?
        html`<select aria-label="${title}" name="${key}" ${req}>${options(type, value)}</select>` :
        html`<input type="${type || 'text'}" aria-label="${title}" name="${key}" value="${text}" placeholder="${placeholder}" ${req}>`
    return html`<label class="${large ? 'wide' : ''}">${title}${input}</label>`
  })
}
export function values(form, definitions) {
  const data = {}
  for (const [key, , type] of definitions) {
    const input = form.elements.namedItem(key)
    const text = input.value.trim()
    data[key] = type === 'lines' ? text.split('\n').map(s => s.trim()).filter(Boolean)
      : type === 'check' ? input.checked : text
  }
  return data
}
export class ConnectionError extends Error {}
export async function api(action, data = {}) {
  const response = await fetch(action ? '/api' : '/api/state', action ? {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify({action, data})
  } : {}).catch(() => { throw new ConnectionError('无法连接本地服务，请检查服务是否正在运行。') })
  const result = await response.json()
  if (!response.ok) throw new Error(result.error || '本地服务暂时不可用')
  return result
}
let timer
export function notice(message, error = false) {
  const box = document.querySelector('#notice')
  box.textContent = message
  box.className = error ? 'error' : ''
  clearTimeout(timer)
  timer = setTimeout(() => { box.textContent = '' }, error ? 8500 : 2700)
}
function report(e) {
  const message = e.message === 'Failed to fetch' ? '无法连接本地服务，请检查服务是否正在运行。' : e.message
  if (dialog.open) dialog.querySelector('[role=alert]').textContent = message
  else notice(message, true)
}
actions.close = () => dialog.close()
export function modal(title, contents, save, submit = '保存') {
  show(dialog, html`<form>
    <div class="split modal-head"><h2 id="modal-title">${title}</h2><button type="button" class="plain" data-action="close" aria-label="关闭">${icon('close')}</button></div>
    <div class="modal-body">${contents}</div>
    <footer><div role="alert"></div><div class="row">${button(save ? '取消' : '关闭', 'close')}
    ${save ? html`<button type="submit" class="primary">${submit}</button>` : ''}</div></footer>
  </form>`)
  const form = dialog.querySelector('form')
  form.onsubmit = async e => {
    e.preventDefault()
    if (!save || form.inert) return
    try {
      form.inert = true
      await save(form)
      if (form.isConnected) dialog.close()
    } catch (err) { report(err) }
    finally { form.inert = false }
  }
  dialog.showModal()
}
export async function write(action, data, message = '已保存到本机') {
  const result = await api(action, data)
  await actions.refresh()
  notice(message)
  return result
}
export function edit(title, action, obj, definitions, {before, after, prepare, submit} = {}) {
  modal(title, html`${before}<div class="fields">${fields(obj, definitions)}</div>${after}`, form => {
    const data = values(form, definitions)
    if (obj.id) data.id = obj.id
    return write(action, prepare ? prepare(data, form) : data)
  }, submit)
}
document.addEventListener('click', async e => {
  const control = e.target.closest('[data-action]')
  if (!control) return
  try {
    control.disabled = true
    await actions[control.dataset.action](control.dataset.key, control)
  } catch (err) { report(err) }
  finally { control.disabled = false }
})
