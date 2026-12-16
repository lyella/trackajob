# TrackAJob user guide

How to use the app, screen by screen. Screenshots are in
[screenshots/](screenshots/) and were taken from the current design.

New to the project itself (not just the app)? Read [eli5.md](eli5.md) first.

---

## 1. Sign in or create an account

![Login screen](screenshots/01-login.png)

Enter your email and password. New here? Switch to **Create account** — you
are signed in immediately, and a confirmation link is emailed to you (a red
banner at the top of the app reminds you until you confirm; the app stays
fully usable either way). Forgot your password? Use **Forgot password?** and
follow the emailed link.

The little switch in the top-right corner toggles **light and dark** themes.
Light is the default; your choice is remembered on this device.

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
  form (paste the description too if the page needs JavaScript).
- **Search** by role, company, or notes; **filter chips** narrow by status.
  Both live in the URL, so a filtered view is bookmarkable and shareable.
- Change the status with the dropdown on a card; the history of changes is
  shown at the bottom of the card.
- **Tailor resume** on a card tailors a copy of your resume against that job
  post. **Edit** opens the card's job details.

![On a phone](screenshots/06-mobile.png)

Everything works the same on a phone; the nav scrolls and the preview stacks
on top.

---

## 4. The resume editor

![Resume editor](screenshots/04-editor.png)

Left: the form, section by section (basics, summary, skills, experience,
education). It **autosaves** — watch the "Saved" indicator in the top bar.
Right: a **live preview** that looks exactly like the exported PDF, and an
**ATS check** score above it with concrete fixes (missing sections, weak
bullets, formatting the parser may miss).

Tailoring never invents facts: it may rephrase and reorder, and anything the
base resume does not support is removed and reported in the diff. **Save as
new version** keeps each application's version separate; the version history
lists every version with its date, and you can export any of them.

---

## 5. Statistics

![Statistics](screenshots/05-stats.png)

Your funnel (tracked → applied → interview → offer), applications per week, the
status breakdown, response rate, and where your applications come from. All
of it is computed from your data, and you can **export a CSV** of the raw
applications.

---

## 6. Account

**Password** in the header opens a dialog to get a reset link, and the
danger zone at the bottom of it deletes the account (you confirm with your
password). **Sign out** ends the session on this device.
