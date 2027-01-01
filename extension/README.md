# TrackAJob Chrome extension — "Save job in one click"

Captures the job posting on the current tab (LinkedIn, Indeed, company career
pages, …) and drops it into your TrackAJob tracker with one click.

## Install (developer mode)

1. Open `chrome://extensions` in Chrome/Edge/Brave.
2. Enable **Developer mode** (top right).
3. **Load unpacked** → select this `extension/` folder.
4. Click the puzzle icon → pin "TrackAJob — Save job in one click".
5. Click the extension icon, set **Your TrackAJob address** (default
   `https://trackajob.shairaambrosio.com`; use `http://localhost:5173` for
   local development), then **Save job from this tab** on any job page.

If you self-host on another domain, add it under the extension's
**Details → Extension options / host permissions**, or just change the origin
in the popup — the popup remembers it.

## How it works

1. The popup reads the page's schema.org `JobPosting` JSON-LD; if the board
   has none, it falls back to the `<h1>`/meta description heuristics.
2. It opens your app at `#importing` and `postMessage`s the payload until
   the app acks (same handoff the bookmarklet uses).
3. The app navigates to **Applications** with the add-form prefilled — you
   review and save, so a bad scrape never lands in the tracker silently.
   Indeed links with an explicit `post_apply` marker also prefill **Applied**
   and the **Indeed** source. Their `from`/`tk` visit-tracking parameters are
   removed while the `jk` vacancy identifier is preserved. The form explains
   that the application date is the day you save. Before saving, the app checks
   for an existing card and offers **Open existing** or **Save anyway**.

## Privacy

The page data goes only to the TrackAJob origin you configure — nowhere else.
No analytics, no third-party calls; the code is three small files you can
read in `popup.js`.
