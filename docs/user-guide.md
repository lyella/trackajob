# TrackAJob user guide

How to use the app, screen by screen. Screenshots are in
[screenshots/](screenshots/) and were taken from the current design.

New to the project itself (not just the app)? Read [eli5.md](eli5.md) first.

---

## 1. Sign in or create an account

![Login screen](screenshots/01-login.png)

While the app loads you see a short preload screen — the logo and a progress
bar — while your session is checked:

![Preload screen](screenshots/07-preloader.png)

Then enter your email and password. New here? Switch to **Create account** — you
are signed in immediately, and a confirmation link is emailed to you (a banner at the top of the app reminds you until you confirm; the app stays
fully usable either way). Forgot your password? Use **Forgot password?** and
follow the emailed link.

The switch at the bottom of the dark sidebar toggles **light and dark** themes.
Light is the default; your choice is remembered on this device:

![Dark theme](screenshots/08-dark.png)

---

## 2. Resumes

![Resumes list](screenshots/02-resumes.png)

One **base resume** is all you need to start. Create it, and every tailored
copy you make later is kept as a new **version** of it. From a resume row you
can **Edit**, **Rename**, or **Delete** it, and export it as PDF or DOCX from
inside the editor.

---

## 3. Applications — your pipeline

![Applications](screenshots/03-applications.png)

Each saved job is an **index card**: role and company, where you found it, the
link, your notes (on ruled paper), and a **stamp** showing its status —
Interested, Applied, Interview, Offer, Rejected, Closed. The coloured edge on
the left of each card matches the stamp.

- **Add a job post** at the top, or paste a link and let the importer fill the
  form (paste the description too if the page needs JavaScript). The
  **Chrome extension** in `extension/` does the same from any job page with
  one click — see `extension/README.md`. An Indeed post-apply link prefills
  **Applied** and **Indeed**, removes visit-tracking parameters, and still
  asks you to review and save; its application date is the save date. Before
  any single job is saved, TrackAJob checks for an existing card and offers
  **Open existing** or an explicit **Save anyway**. Same title and company at
  different links is labeled as only a possible duplicate.
- **Import history** (top right) batch-loads past applications from a
  spreadsheet and shows a review ledger — duplicates and invalid rows are
  marked, nothing saves until you confirm.
- **Search** by role, company, or notes; **filter chips** narrow by status,
  and **Follow up** shows only active applications with no recruiter contact
  for 7+ days (those cards also carry an amber follow-up pill).
- **Next actions** (in the sidebar, `#/next`) gathers follow-ups due,
  interview-stage cards, and incomplete cards missing a company or link, in
  that priority order. Due cards have **Log contact today** and **Snooze 7
  days** buttons. You can also choose a custom date in **Edit**. A snoozed
  card is hidden before that UTC date and becomes eligible again on the date
  itself; open **All** to **Unsnooze** it. Snoozing does not rewrite contact
  or status history.
- Change the status with the dropdown on a card; the history of changes is
  shown at the bottom of the card.
- **Tailor resume** on a card tailors a copy of your resume against that job
  post. **Edit** opens the card's details, the **cover letter you sent**, and
  the **last recruiter contact** date (with a "Log contact today" button), and
  the optional **snooze date**.

![On a phone](screenshots/06-mobile.png)

Everything works the same on a phone; the nav scrolls and the preview stacks
on top.

---

## 4. The resume editor

![Resume editor](screenshots/04-editor.png)

Left: the form, section by section (basics, **style**, summary, skills,
experience, education). It **autosaves** — watch the "Saved" indicator in the
top bar. Right: a **live preview** that looks exactly like the exported PDF,
and an **ATS check** score above it with concrete fixes (missing sections,
weak bullets, formatting the parser may miss).

### Customising the PDF/DOCX look

The **Style** section controls the export: **font** (sans/serif/mono), body /
name / heading **sizes**, **line spacing**, **section gap**, page **margins**,
text and **accent colours**, and optional contact **icons**. Links get
brand-aware icons — a GitHub link shows the GitHub mark, LinkedIn the
LinkedIn mark, unknown sites a globe — in the preview (inline SVG) and the PDF
(Font Awesome glyphs). The preview sheet mirrors every change live, and the
settings autosave with the content — each version keeps the look it was sent
with, so exporting an old version from the version history reproduces exactly
what the employer received. The default is the plain ATS-safe look; the ATS
check warns if a colour is too light for parsers to read reliably. Icons are
drawn as text glyphs, never images, so they still extract as text.

Tick **One page only** and the export auto-compacts: body/name/heading sizes,
line spacing, section gaps and margins step down (never below readable floors)
until the resume fits exactly one A4 page — in both PDF and DOCX. The preview
switches to a true A4 frame and a badge tells you whether the current content
fits ("Fits one A4 page") or will be compacted on export ("Over one page —
export auto-compacts to fit").

Tailoring never invents facts: it may rephrase and reorder, and anything the
base resume does not support is removed and reported in the diff. **Save as
new version** keeps each application's version separate; the version history
lists every version with its date, and you can export any of them.

**Preview** (top bar) opens the actual files in-app: the PDF embedded live, and
the DOCX shown as its rendered first page (browsers can't render .docx). The
top bar also exports **PNG** and **JPG** — the first page of the styled PDF
rasterised server-side at 150 dpi, so the image is exactly what the PDF shows.

---

## 5. Statistics

![Statistics](screenshots/05-stats.png)

Your funnel (tracked → applied → interview → offer), applications per week, the
status breakdown, response rate, how many **follow-ups are due**, and where your
applications come from. If you linked applications to the resume version you
sent, the table **"Which resume version gets replies"** compares response and
offer rates per version. All of it is computed from your data, and you can
**export a CSV** of the raw applications.

---

## 6. Account

**Password** in the sidebar opens a dialog to get a reset link, and the
danger zone at the bottom of it deletes the account (you confirm with your
password). **Sign out** ends the session on this device.

The same dialog shows your **recruiter email sync** address
(`jobs+…@…`). Forward recruiter emails there (a mail-account forward rule, or
an inbound route at your mail provider pointing at `POST /api/inbound/mail`
with the `X-Inbound-Secret` header) and TrackAJob matches the message to the
right application by company/title and moves its status — interview invites,
offers and rejections — and logs the rest in the notes. Set
`INBOUND_MAIL_SECRET` and `INBOUND_MAIL_DOMAIN` to enable it; with no secret
configured the endpoint stays disabled.
