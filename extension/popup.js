/* Save the current tab's job posting into TrackAJob.
 *
 * Flow: extract the job from the page (schema.org JobPosting JSON-LD first,
 * heading/meta heuristics as fallback), open the app at #importing, and
 * postMessage the payload there until the app acks. The app (App.tsx)
 * accepts messages only under the #importing hash, then navigates to
 * #/applications with the add-form prefilled — one click on this button is
 * the whole capture; the user only confirms the prefilled form.
 */

const DEFAULT_ORIGIN = 'https://trackajob.shairaambrosio.com'
const statusEl = document.getElementById('status')
const saveBtn = document.getElementById('save')
const originInput = document.getElementById('origin')

function setStatus(text, cls) {
  statusEl.textContent = text
  statusEl.className = cls || ''
}

chrome.storage.sync.get({ origin: DEFAULT_ORIGIN }, (items) => {
  originInput.value = items.origin
})

originInput.addEventListener('change', () => {
  const origin = originInput.value.trim().replace(/\/+$/, '')
  if (origin) chrome.storage.sync.set({ origin })
})

/** Runs in the job-board tab. Must be self-contained (no closures). */
function extractJob() {
  const url = location.href
  const lds = document.querySelectorAll('script[type="application/ld+json"]')
  for (const ld of lds) {
    try {
      const j = JSON.parse(ld.textContent)
      const arr = Array.isArray(j['@graph']) ? j['@graph'] : [j]
      for (const g of arr) {
        if (g && g['@type'] === 'JobPosting') {
          const org = g.hiringOrganization || {}
          return {
            title: String(g.title || ''),
            company: String(org.name || ''),
            description: String(g.description || '').replace(/<[^>]+>/g, ' '),
            url,
          }
        }
      }
    } catch (e) { /* malformed JSON-LD, try the next block */ }
  }
  const h = document.querySelector('h1')
  const metaDesc = document.querySelector('meta[name="description"], meta[property="og:description"]')
  const descBlock = document.querySelector('[class*="description" i], [id*="description" i]')
  return {
    title: h ? h.innerText.trim() : document.title,
    company: '',
    description: (descBlock ? descBlock.innerText : metaDesc ? metaDesc.content : document.body.innerText).slice(0, 20000),
    url,
  }
}

/** Runs in the opened TrackAJob tab: retry the postMessage until acked. */
function pushToApp(job, origin) {
  if (window.__tjPushed) return
  try {
    window.postMessage({ type: 'trackajob-import', job }, origin)
  } catch (e) { /* not loaded yet */ }
}

/** Runs in the opened TrackAJob tab: note the ack so the popup can stop. */
function watchAck() {
  if (window.__tjWatching) return
  window.__tjWatching = true
  window.addEventListener('message', (ev) => {
    if (ev.data && ev.data.type === 'trackajob-import-ack') window.__tjAck = true
  })
}

saveBtn.addEventListener('click', async () => {
  saveBtn.disabled = true
  setStatus('Reading this page…')
  const origin = (originInput.value.trim().replace(/\/+$/, '')) || DEFAULT_ORIGIN
  chrome.storage.sync.set({ origin })

  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true })
  if (!tab || !tab.id) {
    setStatus('No active tab.', 'err')
    saveBtn.disabled = false
    return
  }

  let job
  try {
    const [res] = await chrome.scripting.executeScript({
      target: { tabId: tab.id },
      func: extractJob,
    })
    job = res && res.result
  } catch (e) {
    setStatus('Cannot read this page (browser-internal pages are blocked).', 'err')
    saveBtn.disabled = false
    return
  }
  if (!job || !job.title) {
    setStatus('No job details found on this page — use “Add job post” in the app.', 'err')
    saveBtn.disabled = false
    return
  }

  setStatus('Opening TrackAJob…')
  const appTab = await chrome.tabs.create({ url: `${origin}/#importing`, active: true })

  const appTabId = appTab.id
  let tries = 0
  const timer = setInterval(async () => {
    tries += 1
    try {
      await chrome.scripting.executeScript({ target: { tabId: appTabId }, func: watchAck })
      await chrome.scripting.executeScript({
        target: { tabId: appTabId },
        func: pushToApp,
        args: [job, origin],
      })
      const [ack] = await chrome.scripting.executeScript({
        target: { tabId: appTabId },
        func: () => !!window.__tjAck,
      })
      if (ack && ack.result) {
        clearInterval(timer)
        setStatus(`Saved — check the “Add job post” form in the TrackAJob tab.`, 'ok')
        saveBtn.disabled = false
        return
      }
    } catch (e) { /* tab still loading */ }
    if (tries >= 25) {
      clearInterval(timer)
      setStatus('Opened TrackAJob but could not deliver the data. Reload the tab and try again.', 'err')
      saveBtn.disabled = false
    }
  }, 700)
})
