# DK Returns: Setup, Testing Guide and Answers

For the Dentalkart ERPNext assignment, on ERPNext v15.

**How to read this:** work through it top to bottom. All names, prices and GSTINs are sample data. "Expected" figures are calculated from that data, not observed on your site, so compare them with your ledgers and record what you see. The app code was not reviewed.

**Deadline:** the PDF is dated 21 Dec and allows 3 calendar days, so plan for about 24 Dec and confirm the exact date.

## 0. Fix these first

Differences between your earlier guide and the PDF:

| # | PDF asks | Earlier guide says | Action |
|---|---|---|---|
| 1 | **Hide** Delivery Note once there are items (D5) | Field stays visible, read-only | Change the client script |
| 2 | New company `Demo Dental Pvt Ltd` | Uses `Demo Dental Pvt Ltd (Demo)` | Create your own company |
| 3 | Part A done by hand: 5 batch/expiry items, buying, selling, GST | Seeded `DKT-FUNC-*` data | Follow sections 2 to 5 |
| 4 | Batch must be one delivered on the line | Multi-batch lines are a known boundary | Run test T9 |
| 5 | Tell them the scan time | Not mentioned | Measure it (section 8) |

For D5, the script should do something like this on refresh and whenever rows are added or removed:

```js
frm.toggle_display("delivery_note", !(frm.doc.items || []).some(r => r.item_code));
```

## 1. Site setup

```bash
bench new-site dktest
bench --site dktest install-app erpnext
bench get-app india_compliance https://github.com/resilient-tech/india-compliance --branch version-15
bench --site dktest install-app india_compliance
bench --site dktest install-app dk_returns
```

If `dktest` already holds seeded data, use a new site name. India Compliance provides the HSN and GST fields.

### Company
| Field | Value |
|---|---|
| Name | Demo Dental Pvt Ltd |
| Abbreviation | DDPL |
| Currency / Country | INR / India |
| Perpetual Inventory | Enabled |
| Address state / GSTIN | Maharashtra / `27AAACD1234E1Z9` (dummy) |

### Settings (copy this table into your README)
| Where | Setting | Value | Why |
|---|---|---|---|
| Company | Enable Perpetual Inventory | On | Stock movements post to the general ledger |
| Stock Settings | Activate Serial / Batch No for Item (if shown) | On | Allows batches |
| Stock Settings | Pick Serial / Batch Based On | **Expiry** | FEFO |
| Stock Settings | Auto Create Serial and Batch Bundle for Outward | On | Picks batches automatically |
| Stock Settings | Use Serial / Batch Fields | On | Simple batch entry on rows |
| Buying Settings | Bill for Rejected Quantity in Purchase Invoice | Off | Do not pay for the 2 rejected units |
| GST Settings | Company GST accounts, HSN validation | Check | Correct CGST/SGST/IGST |

## 2. Part A1: Masters

### Warehouses (leaf, under `All Warehouses - DDPL`)
`Main Store`, `Returns QC Hold`, `Damaged`, `Expired`

### Items
Item Group `Products`, UOM `Nos`, Maintain Stock on. For batch items turn on **Has Batch No** and **Has Expiry Date**. Add the barcode in the Barcodes table and leave Barcode Type blank.

| Item code | Name | HSN | Batch | Barcode | Buy | Sell |
|---|---|---|---|---|---|---|
| DD-COMP-A2 | Composite Syringe A2 4g | 30064000 | Yes | DD000001 | 400 | 650 |
| DD-GIC-15 | Glass Ionomer Cement 15g | 30064000 | Yes | DD000002 | 600 | 900 |
| DD-GLOVE-M | Nitrile Gloves Medium (100) | 40151900 | Yes | DD000003 | 250 | 400 |
| DD-PROPHY-200 | Prophy Paste Mint 200g | 33061020 | Yes | DD000004 | 200 | 320 |
| DD-MIRROR-05 | Mouth Mirror No. 5 | 90184900 | **No** | DD000005 | 80 | 150 |

Set the **GST 5%** Item Tax Template on each item (create it if missing). HSN codes and rates here are for test data only: confirm them in the GST HSN Code list and with a current rate schedule, as GST rates changed in September 2025.

### Batches (create with these expiry dates)
| Batch | Item | Expiry |
|---|---|---|
| COMP-LATE | DD-COMP-A2 | 30-06-2028 |
| COMP-EARLY | DD-COMP-A2 | 30-06-2027 |
| GIC-B1 | DD-GIC-15 | 31-12-2027 |
| GLOVE-B1 | DD-GLOVE-M | 31-12-2029 |
| PROPHY-B1 | DD-PROPHY-200 | 30-09-2027 |

Creating COMP-LATE first shows that picking follows expiry, not arrival order.

### Parties and price lists
| Record | Name | State | GSTIN (dummy) |
|---|---|---|---|
| Supplier | Acme Dental Supplies | Maharashtra | `27AAACS5678K1ZT` |
| Customer 1 | Smile Care Clinic | Maharashtra | `27AAACM4321L1ZJ` |
| Customer 2 | Bright Teeth Dental | Karnataka | `29AAACP8765M1ZM` |

Give each an address with a PIN code matching the state. Create price lists `DD Buying` (Buying) and `DD Selling` (Selling), then add the Item Prices above.

## 3. Part A2: Buying

**1. Purchase Order** to Acme, target `Main Store`, in-state GST template.

| Item | Qty | Rate | Amount |
|---|---|---|---|
| DD-COMP-A2 | 100 | 400 | 40,000 |
| DD-GIC-15 | 50 | 600 | 30,000 |
| DD-GLOVE-M | 100 | 250 | 25,000 |
| DD-PROPHY-200 | 60 | 200 | 12,000 |
| DD-MIRROR-05 | 50 | 80 | 4,000 |

Expected: net 1,11,000; CGST 2,775; SGST 2,775; total **1,16,550**.

**2. Purchase Receipt** from the PO (Create > Purchase Receipt):
- Split composite into two rows: COMP-LATE 60 and COMP-EARLY 40.
- Gloves: Accepted 98, Rejected 2, Rejected Warehouse `Damaged`, batch GLOVE-B1.
- Assign the batch on every other batch row.

Check: Main Store has composite 100, GIC 50, gloves 98, prophy 60, mirror 50. Damaged has 2 gloves (expected at zero value).

**3. Purchase Invoice** from the receipt. Expected: net 1,10,500; GST 5,525; total **1,16,025**.

## 4. Part A3: Selling

**Sales Orders**, source `Main Store`, price list `DD Selling`:

| SO | Customer | Lines | Net | Tax | Total |
|---|---|---|---|---|---|
| SO1 | Smile Care | COMP 20, GLOVE 10, MIRROR 5 | 17,750 | CGST 443.75 + SGST 443.75 | 18,637.50 |
| SO2 | Bright Teeth | COMP 50, GIC 10, PROPHY 10 | 44,700 | IGST 2,235 | 46,935 |

**Delivery Notes:** create DN1 from SO1 and **submit it before** creating DN2 from SO2. Leave batches blank so ERPNext picks them.

Expected FEFO result:
- DN1: COMP-EARLY 20
- DN2: COMP-EARLY 20 + COMP-LATE 30 (one line, two batches)

Open the Serial and Batch Bundle on each line and take a screenshot.

**Sales Invoices:** create one from each DN, with Update Stock off.

Stock afterwards: composite 30 (all COMP-LATE), GIC 40, gloves 88, prophy 50, mirror 45.

**README text for FEFO:** "Each batch has an expiry date, and Stock Settings > Pick Serial / Batch Based On is set to Expiry. With automatic bundle creation on, the Delivery Note takes the earliest-expiring batch first and splits a line across batches when needed."

## 5. Part A4: One standard return by hand

1. Open DN1 > Create > Sales Return.
2. Keep only DD-COMP-A2, qty **-1**, warehouse `Returns QC Hold`, batch COMP-EARLY.
3. Submit. Then open View > Stock Ledger and View > Accounting Ledger.

**Expected write-up** (verify, then add your document number):
- **Document:** one return Delivery Note against DN1, plus its Serial and Batch Bundle.
- **Stock ledger:** +1 DD-COMP-A2 into Returns QC Hold, incoming rate ₹400.
- **General ledger:** debit the QC Hold stock account (usually Stock In Hand) ₹400, credit Cost of Goods Sold ₹400. No revenue, GST or receivable entry.
- **Batch:** COMP-EARLY, because that is the batch DN1 delivered. A return must trace to what was sent out.
- **Stock value:** rises by ₹400, the original cost, not the ₹650 selling price. COGS falls by ₹400.
- **Money:** the customer still owes the invoiced amount until finance raises a credit note (₹650 + ₹32.50 GST), with Update Stock **off**.

## 6. Part A5: Answers

**1. Return against a Delivery Note vs a Credit Note with Update Stock**

A return Delivery Note records only the goods coming back: stock ledger, plus stock value and COGS. A Credit Note is a return Sales Invoice: it reverses revenue, GST and what the customer owes. With Update Stock ticked, it also receives the goods, in one document.

For a business that invoices at dispatch with one document (a Sales Invoice with Update Stock), I would use a Credit Note with Update Stock, so stock, GST and receivable cannot get out of step. Where dispatch is a Delivery Note followed by an invoice, as in this assignment, I would use a return Delivery Note when the warehouse receives the parcel, and a Credit Note without Update Stock once finance approves. This lets the warehouse record condition without deciding the refund. The risk is a forgotten credit note, so returns awaiting credit should be reported. Never move the same stock with both.

**2. Why not return straight into Main Store?**

Main Store is sellable stock. A returned item may be damaged, tampered with, expired or wrongly stored, and could be shipped to another clinic. With FEFO, a returned near-expiry batch would also be picked first. Hold it in QC until someone inspects it.

**3. What does perpetual inventory change for warehouse transfers?**

Every stock movement updates the stock accounts as it happens. A transfer between warehouses linked to different accounts debits the destination account and credits the source. If both use the same account, there is no net change in the general ledger. Either way, a plain transfer at cost changes neither total stock value nor profit.

## 7. Parts B and D: Checks

**Return Reasons:** Wrong item, Damaged in transit, Customer changed mind (Customer Return); RTO – customer not available (RTO). All Active.

**Returns Settings:** Good → Returns QC Hold; Damaged → Damaged; Expired → Expired; Wrong item → Returns QC Hold (the PDF does not specify this one, so say you chose it).

**Users:** one with `Returns Executive`, one with `Stock Manager`, neither with System Manager.

| Check | Pass when |
|---|---|
| DocTypes | Custom is off; JSON files are in the app |
| Naming | `RGE-.YYYY.-.#####` |
| AWB, Customer, Return document, Target warehouse | Unique among submitted; the other three read-only |
| Delivery Note Item | Hidden and filled |
| Hook | `doc_events` in `hooks.py` blocks cancel of the original DN |
| Fixtures | Listed in `hooks.py` and files present in the repo |
| Return Receipt | Company header, entry barcode, AWB, customer, batch, qty, condition, signature; **10 rows fit on one A5 page** |
| Report | Filters: date range, customer, reason. Columns: reason, condition, entries, units, value |
| Delivery Note | Read-only Returned qty updates on submit and cancel |
| Workspace | Three shortcuts and the number card |

## 8. Part C: Test run

Use DN1 (after A4: composite returnable 19, gloves 10, mirror 5).

### T1: Mixed-condition return (use this for the recording)
AWB `AWB-1001`, DN1, reason Damaged in transit. Scan, then set quantities and conditions. If a scan adds to an existing row, add a manual row for the second condition.

| Item | Batch | Qty | Condition | Target | Value at sell | Value at cost |
|---|---|---|---|---|---|---|
| COMP | COMP-EARLY | 4 | Good | Returns QC Hold | 2,600 | 1,600 |
| COMP | COMP-EARLY | 2 | Expired | Expired | 1,300 | 800 |
| GLOVE | GLOVE-B1 | 3 | Damaged | Damaged | 1,200 | 750 |
| MIRROR | none | 2 | Wrong item | Returns QC Hold | 300 | 160 |

Submit. Expected:
- Status Returned, with one submitted return DN linked.
- Balances: QC Hold composite 5 (includes the A4 unit) and mirror 2; Expired composite 2; Damaged gloves 5.
- Stock value rises by ₹3,310.
- Report: 11 units, value ₹5,400, 1 entry in each of the four groups.

### Other tests

| ID | Do this | Expected |
|---|---|---|
| T2 | Scan the same barcode twice on a new draft | One row, qty 2, one server call per scan |
| T3 | Scan `DD000002` (GIC) on DN1 | Red message, no row |
| T4 | Scan `XXXX`; scan before choosing a DN | Clear error |
| T5 | New entry, COMP 14 (only 13 remain) | Refused, nothing created |
| T6 | COMP with batch COMP-LATE on DN1 | Wrong-batch error |
| T7 | Reuse `AWB-1001` | Refused |
| T8 | Draft or cancelled DN, or another company's DN | Refused |
| T9 | On DN2, return 25 of COMP-EARLY (only 20 delivered) | **Should be refused.** If accepted, add a per-batch limit |
| T10 | Two rows for one DN line that together exceed the limit | Refused (rows are summed) |
| T11 | Cancel as Returns Executive, then as Stock Manager | First blocked; second cancels the return DN and reverses stock |
| T12 | Cancel DN1 while T1 is submitted | Blocked with a clear message |
| T13 | Invoice the return DN (Credit Note), then cancel the gate entry | Blocked with a clear message |
| T14 | Force a submit failure (for example, make a target warehouse a group in Returns Settings on a draft) | No return DN, no ledger entries, entry still draft |

Run T11 last, or on a second entry, so T1 stays available for the recording.

**T14 note:** this may fail at validation, before the return is created. To prove rollback, temporarily raise an exception after the return DN is submitted inside `on_submit`, confirm nothing remains, then remove it.

**Scan time:** open browser DevTools > Network, scan five times, and note the time of the scan method call. Report the typical value and your machine.

### Automated tests
```bash
bench --site dktest set-config allow_tests true
bench --site dktest run-tests --app dk_returns 2>&1 | tee test_output.txt
```
At least four tests creating their own data: mixed-condition return (warehouses and batches), over-return refused, wrong batch refused, cancel reverses stock. With India Compliance installed, test items may need HSN codes and the test company may need GST details.

### Fresh-install check (do this before submitting)
```bash
bench --site dktest export-fixtures --app dk_returns
bench new-site dkfresh
bench --site dkfresh install-app erpnext
bench --site dkfresh install-app india_compliance
bench --site dkfresh install-app dk_returns
```
Confirm the role, print format, report, custom field, workspace, number card and client script all exist. Complete the ERPNext setup wizard before testing transactions.

## 9. README material

### Configuration or code in production?
| Item | Choice | Reason |
|---|---|---|
| Print format | Code (standard Jinja file in the app) | Versioned and reviewed |
| Query report | Code | SQL needs review and tests |
| Returned qty field | Code (custom field created by the app) | The logic depends on it |
| Workspace and number card | Configuration, exported | Users rearrange them |
| Hide Delivery Note | Code (the DocType's own JS) | Part of the form's behaviour, on our own DocType |
| Returns Settings values | Configuration per site | Warehouse names differ |

The assignment asks for these as fixtures; this table is your production opinion.

### What I skipped / would do next
Keep only what is true for your build:
- Automatic credit notes and refunds
- Serial-numbered items
- Per-company warehouse mapping
- Database-level protection against two simultaneous submits with the same AWB or delivery line
- Per-batch remaining quantity (remove if T9 passes)

## 10. Recording (10 minutes maximum) and submission

| Time | Show |
|---|---|
| 0:00–2:30 | Masters, settings, PO > PR > PI, SO > DN > SI, FEFO batches, manual return |
| 2:30–6:00 | Scan, wrong-item error, submit T1 |
| 6:00–7:30 | Return DN and Stock Ledger |
| 7:30–9:00 | Report and Return Receipt |
| 9:00–10:00 | Cancel block and test output |

- [ ] Git repository with small, meaningful commits; reviewers added as viewers
- [ ] README: setup, Part A notes and answers, settings, skipped items, next steps
- [ ] Fixtures and tests committed
- [ ] `test_output.txt` showing a pass
- [ ] Screen recording

For the live walkthrough, be ready to explain the over-return query, how rollback works, and why cancel order matters. Practise one small change, such as adding a new condition.
