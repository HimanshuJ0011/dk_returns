# DK Returns: Functional User Guide and Test Plan

This guide is for warehouse and QA users validating the **DK Returns** app in ERPNext v15. It covers the return-gate workflow, expected stock effects, reports, printing, and common validation checks.

> **Use a test site.** Submitting a Return Gate Entry creates and submits a stock-moving return Delivery Note immediately. Do not run these tests against live inventory unless the business has approved the transactions.

## 1. Open the Returns workspace

On the `dktest` bench site, open the ERPNext Desk and select the **Returns** workspace. Its shortcuts are:

- **Return Gate Entry**: receive and process a parcel.
- **Returns by Reason and Condition**: review submitted return activity.
- **Returns Settings**: configure destination warehouses (Stock Manager/System Manager only).

For a remote VS Code workspace, forward port `8001` in the VS Code **Ports** panel before using `http://localhost:8001/app/home` from your laptop browser. Sign in with an ERPNext user that has access to the site.

## 2. Roles and access

| Role | Main access |
|---|---|
| Returns Executive | Create, edit, submit, print, and read Return Gate Entries; read the linked ERPNext masters and Delivery Notes. Cannot cancel or amend. |
| Stock Manager | Full Return Gate Entry access, including cancel/amend; can maintain Return Reasons and Returns Settings. |
| System Manager | Full access, including setup and permissions. |
| Stock User | Read and report access only. |

Ask an administrator to assign the required role to the test user. A user also needs read access to the original Delivery Note, its items, and the related masters.

## 3. Check setup before testing

Complete these checks once for the test site:

1. **Returns Settings**: set a leaf (non-group) warehouse for each condition:
   - Good
   - Damaged
   - Expired
   - Wrong Item

   Each warehouse must belong to the same company selected on the Return Gate Entry. By default, Good and Wrong Item may both use **Returns QC Hold**. Good items are not sent straight to sellable stock.
2. **Return Reason**: make sure the required reason is active. Sample reasons may include *Wrong item*, *Damaged in transit*, *Customer changed mind*, and *RTO - customer not available*. The reason's Return Type is fetched onto the entry.
3. **Test source Delivery Note**: use a submitted, non-return Delivery Note for the same company. It must contain the test item and have returnable quantity remaining.
4. **Items and barcodes**: for scan tests, each test Item needs an Item Barcode record. Use a batch-tracked item delivered with a known batch for batch tests; use a non-batch item for the no-batch test.
5. **Stock**: ensure the original Delivery Note and the return destination warehouses are valid for stock transactions.

If a destination is missing, belongs to another company, or is a group warehouse, submission will fail. Use separate disposable source Delivery Notes for tests that submit or cancel stock transactions.

### Seeded test data on `dktest`

The test site now has an isolated data set ready to use:

| Purpose | Test record |
|---|---|
| Company | `Demo Dental Pvt Ltd (Demo)` |
| Source Delivery Note | `MAT-DN-2026-00001` (submitted; 10 batch units and 10 non-batch units remain available initially) |
| Batch item / barcode / batch | `DKT-FUNC-BATCH` / `DKT-FUNC-0001` / `DKT-FUNC-BATCH-01` |
| Non-batch item / barcode | `DKT-FUNC-PLAIN` / `DKT-FUNC-0002` |
| Item not on the source Delivery Note | `DKT-FUNC-OTHER` / `DKT-FUNC-0003` |
| Customer | `DKT Functional Test Customer` |
| Reasons | `DKT Functional Test - Customer Return`; `DKT Functional Test - RTO` |
| Condition warehouses | `DKT Functional Test QC Hold - DDPLD`; `DKT Functional Test Damaged - DDPLD`; `DKT Functional Test Expired - DDPLD` |

Use the barcode values directly in **Scan Barcode** if there is no physical scanner. Barcode `DKT-FUNC-0003` is intentionally not on the source Delivery Note and is useful for the wrong-item test. No Return Gate Entries have been pre-created or submitted, so the first tester can start with a clean return workflow. The initial remaining quantities will decrease as successful test entries are submitted.

## 4. What the user enters

Create a new **Return Gate Entry** and fill in:

- **Company**: defaults from the user's default Company; it must match the source Delivery Note.
- **AWB Number**: required; use a unique value for each submitted entry.
- **Courier**: optional.
- **Delivery Note**: select the original submitted delivery, not a return Delivery Note.
- **Return Reason**: required and active.
- **Received On**: defaults to the current date and time.
- **Items**: scan or add each returned item, then confirm quantity, batch, condition, and target warehouse.

The Customer, Customer Name, and Return Type are fetched from the selected Delivery Note and Return Reason. The Delivery Note stays visible and becomes read-only once an item is selected, preventing the source from changing underneath the rows. Remove all item rows first if the wrong Delivery Note was selected.

### Scanning an item

1. Select the Delivery Note before scanning.
2. Scan/type the barcode in **Scan Barcode**.
3. The app finds the Item Barcode, checks that the item exists on that Delivery Note, and adds a row or increments the matching item-and-batch row by one.
4. A scanned row defaults to **Good**; change the condition if inspection shows otherwise. The target warehouse should update from Returns Settings.
5. Confirm the batch and quantity before saving. For a line with multiple delivered batches, explicitly verify the batch is one of the batches on that line.

The app shows an orange alert if the scanned quantity exceeds the remaining quantity; the server also blocks an over-return at validation. Unknown barcodes, items not on the source Delivery Note, and scans before selecting a Delivery Note are rejected.

Manual item rows are also available. The item must still be on the selected Delivery Note, and a batch-tracked line must use a batch delivered on that line.

## 5. Save, submit, and verify stock

1. Click **Save** to keep the entry as a draft. A saved entry with items normally shows **Received**; no return stock movement has happened yet.
2. Review every row, then click **Submit**.
3. On successful submission, status becomes **Returned** and the app creates a linked, submitted **return Delivery Note**. Open it using the **View > Return Delivery Note** button.
4. Confirm the return Delivery Note is marked as a return against the selected original Delivery Note. Its returned item rows should use negative quantities and the configured destination warehouses.
5. Check the Stock Ledger / warehouse balances: returned quantity should enter the mapped condition warehouse, not automatically return to sellable Main Store. The original delivery's returned-quantity fields are refreshed when available.

Submitting the gate entry records the stock return only. It does **not** create a Sales Invoice credit note, refund, or customer payment. Finance processes any refund/credit note separately.

## 6. Fast functional test checklist

Run these checks in a test site with disposable source documents. Record the Return Gate Entry and generated return Delivery Note IDs for each successful test.

| ID | Test | Expected result |
|---|---|---|
| F01 | Scan an item on a submitted Delivery Note; leave condition as Good; save and submit. | Entry becomes Returned; linked return Delivery Note is submitted against the original; stock goes to the Good warehouse (normally Returns QC Hold). |
| F02 | Return separate quantities with Damaged, Expired, and Wrong Item conditions. | Each row goes to its configured warehouse. |
| F03 | Return a non-batch item. | No batch is required; stock goes to the selected condition warehouse. |
| F04 | Scan a barcode not in Item Barcode, then scan an item not on the selected Delivery Note. | Clear error; invalid item is not accepted. |
| F05 | Enter a batch that was not delivered on that Delivery Note line. | Save/submit is rejected with a wrong-batch validation error. |
| F06 | Submit an entry, then attempt another submitted entry with the same AWB. | Duplicate AWB is rejected. |
| F07 | Try zero/negative quantity, no item rows, or a total quantity greater than the original delivered quantity. | Validation blocks the entry; no return Delivery Note or stock movement is created. |
| F08 | Submit one entry, then create another return that exceeds the remaining quantity. | The second entry is blocked; already submitted return Delivery Notes (and stock-updating credit notes, if any) count against the remaining quantity. |
| F09 | As Returns Executive, try to cancel a submitted entry. As Stock Manager, cancel it. | Executive cannot cancel. Stock Manager cancellation cancels the linked return Delivery Note and sets entry status to Cancelled. |
| F10 | While a gate entry is submitted, try to cancel the original Delivery Note or cancel the generated return Delivery Note directly. | Both direct cancellations are blocked; cancel through the Return Gate Entry. |
| F11 | Open **Returns by Reason and Condition** and filter by date range, then optionally Customer and Return Reason. | Only submitted entries in the selected range appear; verify Entries, Units, and value by reason/condition. |
| F12 | Print a submitted entry using **Return Receipt**. | Receipt shows AWB/courier, customer, source Delivery Note, received time, reason, item, batch, quantity, condition, entry barcode, and signature lines. |
| F13 | Open the Returns workspace number card. | **Gate Entries Received Today** counts today's non-cancelled entries. |

For F09, an optional cancellation-guard test can move or invoice the returned stock first, then attempt to cancel the entry. The app should block the cancellation until downstream stock/invoice documents are cancelled. Use disposable test data only.

### Report interpretation

The report groups by Return Reason and item Condition. **Entries** is the number of distinct submitted gate entries in each group; **Units** is the sum of returned quantities; **Value** uses the original selling rate and is not the stock valuation or refund amount. The To Date filter includes that whole date.

## 7. Expected statuses and controls

- **Draft**: new/unsaved entry.
- **Received**: saved entry with received items but not yet submitted; no return stock movement yet.
- **Returned**: submitted entry; linked return Delivery Note has been created and submitted.
- **Cancelled**: gate entry was cancelled and its linked return Delivery Note was cancelled.

The original Delivery Note cannot be cancelled while a submitted Return Gate Entry refers to it. A generated return Delivery Note cannot be cancelled directly; use the gate entry so the records stay in sync.

## 8. Common issues

| Symptom | Check |
|---|---|
| Delivery Note is missing in the picker | It must be submitted, not itself a return, and belong to the selected Company. Confirm the user has Delivery Note read permission. |
| Scan says barcode is unknown | Add/check the barcode under the Item's barcodes and ensure it is saved. |
| Scan says item was not on the Delivery Note | Use the correct original Delivery Note or scan only an item delivered on it. |
| Target warehouse is blank or submit fails | Configure all condition warehouses in Returns Settings; verify company and that each is a leaf warehouse. |
| Batch validation fails | Choose a batch actually present on the selected Delivery Note item line. |
| Over-return validation fails | Check previously submitted returns and reduce the combined quantity to the remaining amount. |
| Cancellation is blocked | Use a Stock Manager; cancel downstream stock movements or invoices first, if any. |
| Report is empty | Widen the received-date range and confirm the gate entries are submitted. |
| `localhost:8001` refuses connection on a laptop | Forward remote port `8001` in VS Code's Ports panel, then reopen the URL. |

## 9. Known boundaries for acceptance testing

- Return Reasons classify the entry as Customer Return or RTO; the app does not automate refunds or credit notes.
- Serial-number items are not supported by this workflow.
- Settings hold one condition-to-warehouse mapping per site; multi-company-specific mappings are not supported.
- Quantity validation is against the original Delivery Note item line. For a line delivered across multiple batches, do not treat it as a complete per-batch remaining-quantity control; verify batches carefully.
- Scanning prefers the first matching Delivery Note line with quantity remaining and the first batch on that line. Verify the selected line/batch when the original delivery has repeated item lines or multiple batches.
- AWB uniqueness is checked against submitted entries in application validation, not by a database unique constraint.
