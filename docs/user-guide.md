# User guide (Phases 1–5)

## Account

1. Open the app and choose **Create an account**. Passwords need at least 10 characters.
2. You stay signed in for up to 14 days on that browser. **Settings** lets you change your name, password (signs out every device) and theme (light, dark or system).
3. Ten wrong passwords in a row lock the account for 15 minutes.

## Projects

- **Projects → New project**: name and platform are required; add type, business domain, application URL, technology stack and description. You become the project's **Owner**.
- The project switcher at the top of the sidebar jumps between your projects.
- **Archive** (Admin or Owner, in project Settings) makes a project read-only and moves it to the Archived tab. **Restore** undoes it.
- **Delete** (Owner only) asks you to type the project name. Members lose access immediately; data is purged after 30 days.

Each project's documents, modules and history are visible only to its members.

## Roles

| Role | Can |
| --- | --- |
| Owner | Everything, including deleting the project and granting Owner |
| Admin | Edit project details, archive/restore, manage members (below Owner), delete modules |
| QA Engineer | Upload and edit documents, create and edit modules, run AI extraction, add, edit, approve and reject requirements |
| Viewer | Read and download |

Add members in **Members** by email; the person must already have an account. Anyone can **Leave** a project, except its last Owner.

## Modules

Modules are the product's main areas (for example Authentication, Booking, Payments). In **Modules**:

- **New module** to add one; names are unique within the project.
- **Connections** records which modules a module depends on or affects. Later phases use this for retrieval scope and change impact analysis.

## Documents

In **Documents → Upload documents**, drop or choose files, pick a type (requirement, design, business logic, API documentation, existing test cases, screenshot, other) and optionally a module.

- Supported: PDF, DOCX, XLSX, CSV, TXT, MD, JSON, PNG, JPG, WebP, up to 25 MB each.
- The same file cannot be uploaded twice in a project; you are told which document already holds it.
- Every upload is read and indexed in the background: **Queued → Indexed**. PDF pages, Word headings and tables, and spreadsheet sheets are kept, so search results and citations can name the page or sheet.
- Scanned pages and images need OCR on the server. Without it the document shows **No text found** with a warning; after OCR is installed, open the document and choose **Reprocess**.
- Open a document to edit its title, type and module, see its versions and how many searchable passages it has, upload a new version, download any version, read the extracted text, reprocess or delete it.

## Knowledge search

**Knowledge search** finds passages in this project's current documents by meaning and by keyword, for example "when can a coupon not be applied?". Results show the document, version and page or sheet. Choosing a module also searches its connected modules and documents that have no module. Other projects' documents are never searched.

## Requirements

**Requirements** (in the project, or via **Requirement Analysis** in the sidebar) is the reviewed list of what the product must do. Every requirement has a permanent key such as `REQ-001`.

- **Add requirement** to write one yourself.
- **Extract with AI** (when an administrator has configured a language model): pick indexed documents and, optionally, add instructions. The AI proposes requirements as **drafts**. Each one quotes the exact sentence it came from; proposals whose quotes cannot be found in the document are thrown away. The result panel lists how many were created, merged or flagged, and **open questions** the documents leave unanswered.
- Open a requirement to see its sources (quote, document, page), approve or reject it, or edit it. Editing never overwrites: it saves a new version, and an approved requirement goes back to **Draft** until someone approves the new version. **History** shows every version; **Compare** shows what changed.
- A warning such as "similar to REQ-004" marks a likely duplicate. Compare before approving.
- Filter by status, type, priority and module, search by key or text, and approve or reject several at once.

## Designs (Figma Analyzer)

**Designs** (or **Figma Analyzer** in the sidebar) holds the project's screens in flow order.

- **Upload screenshots**: PNG, JPEG or WebP, up to 30 at a time. They keep the order you pick them in.
- **Figma**: a project admin connects once with a Figma personal access token (in Figma: Settings › Security › Personal access tokens; read-only file access is enough). The token is stored encrypted and never shown again. Then paste a file link, tick the frames you want and **Import**.
- With a language model configured, each screen is analysed into components, UI states (loading, empty, error), flows and open questions. Every component is marked **Observed** (visible), **Inferred** (the AI assumed it) or **Unknown** (the design does not say). Without a model, use **Edit** to describe the screen yourself.
- Open a screen to see the image beside its analysis, correct it, and **Approve analysis**. Only approved screens are used for gaps and test cases. Editing an approved screen sends it back to draft.

## Gaps

**Gaps** lists what the requirements and designs leave undefined or contradict: missing validations, states, error handling, permissions, conflicting rules and more. **Run gap analysis** (needs a model) checks one module at a time.

- Each gap quotes its evidence. **Confirmed** means the sources show it directly; **Assumption** is the AI's reading, so check it. Gaps without evidence are thrown away.
- Move gaps through **Open → Under review → Accepted or Rejected → Resolved**, one at a time or in bulk. Accepted gaps are covered by the test case generator.

## Test cases

**Test cases** shows TC ID, Module, Title and Expected Result. Every title starts with "Verify that", and every case keeps a permanent ID such as `TC_001`.

- **Add test case** to write one; **Generate with AI** to generate from approved requirements, approved designs and accepted gaps, by module, requirement, role or test type. Each generated case lists its sources; cases the AI cannot back with a source are dropped.
- Edit a case to save a new version (history is kept), approve or reject it, or select several and approve them at once.
- **Export** to Excel, CSV or PDF in the default four columns, or extended with steps, type, priority and sources. The export follows your filters, so filter by **Approved** to export only reviewed cases.

## Bug reports

**Bug reports** turns a bug title, plus whatever evidence you have, into a full report.

- Only the title is required. Add the module, platform, device, what happened, notes, screenshots or a recording if you have them.
- Steps the AI had to infer are labelled **inferred**, and anything not in your evidence is marked **Needs confirmation**. The AI suggests a root cause only when a project source supports it.
- Choose the **Professional QA** or **[BUG] report** style, then **Copy** the report as Markdown or download it. Edit the report and untick fields once you have confirmed them; **Mark final** is available when nothing is left to confirm.

## Automation

**Automation** (or **Automation Center** in the sidebar) turns approved test cases into Playwright scripts and runs
them in an isolated sandbox.

- **Environments** (project admins): add the URL scripts may open, any other hosts it needs (an auth or CDN host),
  what to capture (screenshots, traces, videos) and secrets such as `E2E_USERNAME`. Secret values are stored
  encrypted and never shown again. **Authorize** the environment; editing its URL or hosts removes the authorization.
- **Scripts**: **Generate with AI** from approved test cases (TypeScript, page objects, locators, assertions, test
  data and fixtures), or **Write script** to start from a template. Each test is titled with its TC ID.
  Every saved version is checked; problems such as importing Node modules, reading other environment variables or
  bypassing the network guard are listed and block approval. Edit the files to make a new version, **Explain** for a
  plain-language walkthrough with risks and locator advice, **Approve**, and **Zip** to download.
- **Run** an approved script on an authorized environment. **Runs** shows each test's result, error, screenshot,
  trace and page snapshot. **Analyse failure** asks the AI whether it is an application defect, a script or locator
  problem, test data, environment or timing, quoting the error, snapshot or code it relied on; a diagnosis it cannot
  back up is shown as "unknown". **Create bug report** turns a failure into a draft bug from the recorded steps,
  error and screenshot. **Execution report** downloads a Markdown summary.
- **Explore**: give a start path and a goal. The AI drives a sandboxed browser to learn the pages and stable
  locators. Every tool call is logged; clicks, typing and submits wait for you to **Approve** or **Refuse**. It can
  only open the environment's hosts. Locators from completed sessions are used for later script generation.

## Traceability and change impact

**Traceability** lists every requirement with the design components, gaps, test cases, bugs and automation scripts
that trace back to it, how many approved tests cover it, and the last run of its scripts. Filter by module or
status, or show only requirements without an approved test.

- When a requirement is edited, test cases written for the older version are marked **outdated**.
- Open a requirement and **Analyse impact of the latest change** to see what changed, the impacted (and connected)
  modules, the test cases, scripts, gaps and bugs. For each outdated test case choose **Still valid**, **Obsolete**
  (rejects it) or **Later**. With a language model, **Suggest updates and regression tests** proposes rewritten test
  cases (applied as a new version that needs approval again) and new regression scenarios (created as drafts).
  Nothing changes until you decide.
- Test cases can be linked to requirements by hand in the test case form (**Requirements it tests**).

## Reports

**Reports** (or **QA Reports** in the sidebar) shows requirements, test coverage (approved requirements with an
approved test), test cases, gaps, bug reports, automation runs and their pass rate, with charts for executions per
day, the automation success rate, bugs by severity, gaps by priority and coverage by module. Filter by module, date
range and status. Every chart has a table view. All numbers come from stored data.

## Working as a team

- Every requirement, gap, test case, bug report and script has a **Discussion**. Use **Mention…** to notify a
  project member, and set a **Reviewer** (QA engineers and up).
- The bell at the top shows mentions, review requests and comments on what you review. The dashboard lists what is
  **Assigned to me**.

## GitHub

With a repository connected (see the setup guide), **Pull request** on an approved script opens a pull request with
the suite and a GitHub Actions workflow. Its results come back as runs marked **CI**, with a link to the GitHub run.

## Activity and dashboard

- **Activity** lists every change in the project with who made it and when.
- The **Dashboard** shows totals across your projects (requirements, test cases, gaps, bug reports, automation runs and their pass rate), recent activity and background jobs, computed from stored data only.
