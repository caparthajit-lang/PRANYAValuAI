# PRANYAValuAI – Setup and User Manual

PRANYAValuAI is a valuation decision-support tool. It prepares equity valuations (DCF, market multiples, net asset value), works out cost of equity and WACC, and produces the report as Word, PDF and Excel files.

You receive **one file**: `PRANYAValuAI.exe`. Nothing else needs to be installed.

> PRANYAValuAI supports professional judgement and does not replace it. Every conclusion, assumption and disclosure must be reviewed and approved by a qualified professional before use.

---

## 1. What you need

| Item | Requirement |
|---|---|
| Operating system | Windows 10 or Windows 11 (64-bit) |
| Free disk space | About 1 GB: 150 MB for the program, plus room for temporary files, your data and reports |
| Browser | Any current browser (Edge, Chrome or Firefox). The app opens in your default browser. |
| Internet | Not needed. The app runs entirely on your own computer. |
| Administrator rights | Not needed. |

---

## 2. Put the file in its own folder

The app keeps all your work (database, uploaded documents and generated reports) in a folder named **`data`**, which it creates **next to the EXE**. So, before the first run:

1. Create a folder you will keep, for example `Documents\PRANYAValuAI`.
2. Move `PRANYAValuAI.exe` into that folder.
3. Always start the app from that folder.

Do **not** run the EXE from inside a ZIP file, from your Downloads folder or from an email attachment. If you do, your work ends up somewhere you may later delete.

```
Documents\PRANYAValuAI\
├── PRANYAValuAI.exe      <- the file you received
└── data\                 <- created automatically on first use (your work lives here)
    ├── pranyavaluai.db   <- database: clients, assignments, approvals, audit trail
    ├── uploads\          <- documents you upload
    └── outputs\          <- generated reports (DOCX, PDF, XLSX)
```

---

## 3. Start the app

1. Double-click **`PRANYAValuAI.exe`**.
2. **First run only – Windows security warning.** Windows may show "Windows protected your PC" because the file is not code-signed. Click **More info**, then **Run anyway**. If your antivirus asks, allow the file.
3. A black **console window** opens. This is the app's engine. **Keep it open** while you work, and you can minimise it.
4. After about **30–60 seconds**, your browser opens the app at `http://127.0.0.1:8501`. The first start of the day is the slowest, because the EXE unpacks itself first.

If the browser does not open by itself, look in the console window for the line `PRANYAValuAI running at http://127.0.0.1:…`. Then type that address into your browser.

> The address `127.0.0.1` means "this computer only". The app is not reachable from the internet or from other computers.

### Stop the app

Close the browser tab, then **close the console window**. Closing only the browser leaves the app running in the background.

---

## 4. Quick tour with the demo

The app includes a **fictitious** company, *Demo Precision Components Private Limited*, so you can try the full workflow. All demo data is synthetic and labelled as such.

1. In the left menu, open **Engagement → Assignments**.
2. Choose one of the two demo buttons:
   - **Load demo – scripted approvals**: loads the demo and completes every review and approval, recording each one in the audit trail. Use this to see a finished valuation and report straight away.
   - **Load demo – I will review & approve**: loads the same data but leaves every review and approval to you. Use this to practise the full workflow. You must complete all the steps in section 6 before a full report can be generated.
3. Pick the assignment in **Active assignment** at the top of the left sidebar.
4. Open **Valuation → Report builder → Generate**, then click **Generate draft DOCX + PDF + XLSX**.
5. Open the **Versions & issue** tab and download the DOCX, PDF or XLSX.

---

## 5. Users and roles

The app runs on one computer with three built-in users. You switch between them under **Control → Settings → User and role → Act as**, then **Switch user**.

| User | Role | Can do |
|---|---|---|
| Demo Valuer (`valuer`) | admin | Everything, including approvals and issuing reports |
| Valuation Analyst (`analyst`) | preparer | Enter and edit data; **cannot approve** |
| Engagement Reviewer (`reviewer`) | reviewer | Review, approve and issue reports |

The current user is shown at the bottom of the left sidebar. Every change and approval is recorded under **Control → Audit trail**.

---

## 6. Workflow for a real assignment

Follow the left menu from top to bottom.

| Step | Page | What to do |
|---|---|---|
| 1 | Engagement → **Clients & companies** | Create the client and company, including shares outstanding and face value |
| 2 | Engagement → **Assignments** | Create the assignment: purpose, basis and premise of value, valuation date, report date, valuer details, scope, intended users |
| 3 | Engagement → **Document centre** | Upload the financial statements (Excel, CSV or PDF) and the trial balance |
| 4 | Engagement → **Financial mapping** | Check the extracted figures against the source documents and **approve** them. Nothing enters the model until you approve it. |
| 5 | Analysis → **Historical analysis** | Review trends and ratios; add and approve any normalisation adjustments |
| 6 | Analysis → **Forecast model** | Enter or import forecast drivers, then approve the scenario |
| 7 | Analysis → **MarketData hub** | Import dated market data: risk-free rate, ERP, cost of debt, peer data |
| 8 | Analysis → **Beta analysis** | Compute regression or bottom-up beta, or record an override with reasons |
| 9 | Analysis → **CAPM / ERP** | Adopt the risk-free rate, beta and ERP (each with a source and date) and **approve** them |
| 10 | Analysis → **WACC** | Adopt the pre-tax cost of debt and tax rate, set the capital structure and approve |
| 11 | Valuation → **Valuation models** | Set the DCF terminal growth and convention; review the multiples and NAV |
| 12 | Valuation → **Adjustments & conclusion** | Complete the DLOC/DLOM assessment, set method weights totalling 100%, write the rationale and approve |
| 13 | Valuation → **Sensitivity** | Review the sensitivity tables |
| 14 | Valuation → **Report builder** | Write and approve the narratives, generate the report, then issue it |

**Approvals need the reviewer or admin role** (see section 5).

---

## 7. Generating the report

Open **Valuation → Report builder**.

### Narrative sections tab

Write or edit the text sections: company background, industry overview, information relied upon, limitations, independence and executive commentary. Then click **Save narrative** and **Approve narrative**.

If you leave **Limitations** and **Independence** blank, the report uses standard wording. The independence wording is a declaration made in the valuer's name, so **read and adjust it for each engagement** before you issue the report.

### Generate tab

- A green message, *"All inputs needed for a complete report are available"*, means you can generate the full report.
- A yellow message lists exactly what is still missing, for example cost of debt not adopted, terminal growth not set, or method weights not totalling 100%. Complete those items and come back.
- If you need to circulate a work-in-progress copy, tick **Generate an incomplete working draft anyway**. The gaps in that copy are marked **[REVIEW REQUIRED]**.

Each generation produces three files:

| File | Contents |
|---|---|
| `PVA-xxxx-vN_DRAFT.docx` | Editable Word report |
| `PVA-xxxx-vN_DRAFT.pdf` | PDF of the same report |
| `PVA-xxxx-vN_workpapers.xlsx` | Excel working papers with live formulas (CAPM, WACC, DCF and more) |

### Versions & issue tab

- Download any version.
- Review the **quality-control checklist**, which compares the report's figures with the calculation engine and the Excel formulas.
- **Issue this version.** This needs the reviewer or admin role, every approval complete and QC passing. An issued report is frozen and can be reproduced exactly later, even if the inputs change afterwards.

The files are also saved in `data\outputs\<assignment number>\v<version>\` next to the EXE.

---

## 8. Back up your work

- **In the app:** Control → Settings → **Create database backup**. This writes `backup_YYYYMMDD_HHMMSS.db` into the `data` folder.
- **Complete backup (recommended):** close the app, then copy the whole **`data`** folder to a safe place. This includes the database, uploaded documents and reports.
- **Restore:** close the app, put the backed-up `data` folder (or `pranyavaluai.db` file) back next to the EXE, and start the app again.

---

## 9. Moving to another computer or installing a new version

- **New version:** close the app and replace `PRANYAValuAI.exe` with the new file in **the same folder**. Keep the `data` folder; your work carries over.
- **Another computer:** copy both `PRANYAValuAI.exe` and the `data` folder, keeping them side by side.

---

## 10. Troubleshooting

| Problem | What to do |
|---|---|
| "Windows protected your PC" | Click **More info → Run anyway** (section 3) |
| Antivirus blocks or deletes the EXE | Ask IT to allow `PRANYAValuAI.exe`. Programs packaged as a single file are sometimes flagged as a precaution. |
| Nothing happens for a while after double-clicking | Wait up to a minute: the first start unpacks the program. Watch the console window for messages. |
| Browser did not open | Type the address shown in the console window (e.g. `http://127.0.0.1:8501`) into your browser |
| Address is `…:8502` or another number | Normal: port 8501 was busy, so the app picked the next free one. Use the address the console shows. |
| "This site can't be reached" | The console window was closed. Start the EXE again. |
| Console window closes immediately | Move the EXE to a folder where you can create files (e.g. inside Documents) and start it again |
| My earlier work is missing | You started the EXE from a different folder. Your work is in the `data` folder next to the copy you used before. |
| Report button is disabled | Read the yellow list on the Generate tab and complete those inputs (section 7) |
| "Approvals incomplete" when issuing | Complete the items listed, and make sure you are acting as reviewer or admin |
| A page shows an error after an update | Close the app, back up the `data` folder, and start again. If the error remains, send the console window text to support. |

---

## 11. Important notes

- **Your data stays on your computer.** The app makes no internet connection unless you set up and authorise an AI provider in Settings. That feature is optional, and off by default.
- **Demo data is fictitious.** Anything labelled SYNTHETIC must never be used for a real engagement.
- **The app never invents market data.** Risk-free rates, ERP, beta and peer data must come from sources you import and approve. Each is recorded with its source and date in the report annexure.
- **Professional responsibility stays with the valuer.** The app does not claim compliance with any valuation standard. The registered valuer remains responsible for the conclusions, disclosures and sign-off.
