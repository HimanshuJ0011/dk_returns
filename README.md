# dk_returns: Returns Gate Entry for ERPNext v15

A warehouse executive scans each returned parcel (customer return or RTO) and its items, and records each item's condition. On submit, the app creates **one standard return Delivery Note** that sends each line to the warehouse for its condition.

Built for **Frappe v15 / ERPNext v15**.

For the warehouse workflow, setup checklist, and fast functional acceptance tests, see the [Functional User Guide and Test Plan](docs/functional-testing-guide.md).

## Install

```bash
cd frappe-bench
bench get-app <this-repo-url>
bench --site <site> install-app dk_returns     # installs doctypes, fixtures, role, default settings
bench --site <site> migrate
```

After install, open **Returns Settings** and check the warehouse for each condition. If warehouses named *Returns QC Hold*, *Damaged* and *Expired* exist in the default company, they are filled in automatically.

### Tests

```bash
bench --site <site> set-config allow_tests true
bench --site <site> run-tests --app dk_returns
```
The tests create their own company (`_DK Test Company`), warehouses, items, batches, stock and Delivery Notes.

## What's inside

| Part | Where |
|---|---|
| Return Reason (master) | `dk_returns/dk_returns/doctype/return_reason` |
| Return Gate Entry + Item | `dk_returns/dk_returns/doctype/return_gate_entry*` |
| Returns Settings (condition → warehouse) | `dk_returns/dk_returns/doctype/returns_settings` |
| Scan API (one call per scan) | `dk_returns/api/scan.py` |
| Returned qty / batch helpers | `dk_returns/utils/returns.py` |
| Delivery Note hooks (`doc_events`) | `dk_returns/overrides/delivery_note.py` |
| Role + permissions + defaults on install | `dk_returns/install.py` |
| Report "Returns by Reason and Condition" | `dk_returns/dk_returns/report/...` |
| Fixtures: print format, number card, workspace, custom fields, client script, reasons | `dk_returns/fixtures/` |
| Tests | `return_gate_entry/test_return_gate_entry.py` |

### Extra fields (beyond the minimum)
- **Company** on the gate entry: needed to check that the Delivery Note belongs to the same company and to filter the DN picker.
- **Customer Name** and **Return Type** (fetched): shown in the list and on the print.
- **Rate** (hidden) on the item: the original base selling rate, kept for the report value.
- **Wrong item warehouse** in Returns Settings: the spec lists 4 conditions but only 3 warehouses. It defaults to Returns QC Hold.
- Custom field **Delivery Note → Return Gate Entry** (on the return DN): traceability back to the gate entry.

### Design notes
- **Already returned** = submitted return Delivery Notes (`dn_detail`) + submitted Credit Notes with Update Stock (`Sales Invoice Item.dn_detail`). Gate entries are **not** added on top, because each submitted gate entry already has a submitted return DN and adding both would count the return twice.
- **Batches in v15** live in *Serial and Batch Bundles*. The batch check accepts any batch in the delivered line's bundle, or its `batch_no`. The return rows set `use_serial_batch_fields = 1` + `batch_no`, and ERPNext builds the bundle on submit. Install switches on *Stock Settings → Use Serial / Batch Fields*.
- **Atomic submit**: the return DN is created inside `on_submit`, in the same request transaction. Any error rolls back both. There is no `frappe.db.commit()` anywhere.
- **Cancel**: `on_cancel` cancels the return DN first. If ERPNext refuses (stock already moved, invoiced, etc.), the cancel is blocked with a clear message and everything rolls back. Cancelling the return DN directly from its own form is also blocked; you have to go through the gate entry.
- **Permissions**: Returns Executive can create, submit and delete drafts, but not cancel. Stock Manager can cancel and amend. The return DN is inserted with `ignore_permissions`, because the permission on the gate entry is what controls the action. The executive only gets *read* on Delivery Note, Item, Batch, Customer and Warehouse (added on install with `add_permission`, which keeps the standard perms).
- **Scan speed**: one `frappe.call` per scan. The time is logged to the browser console and shown in the green toast. *Fill in your measured timing here* (typically ~30–80 ms on a local bench).

### Report: why a Script Report
The spec asks for a Query Report. A Query Report passes filters to SQL as `%(customer)s`, and the desk does not send empty filters, so leaving *Customer* or *Reason* blank raises a `KeyError`. I shipped it as a **standard Script Report** in the app instead: same filters and columns, the SQL lives in code, and it is version-controlled.

## Part A: Standard ERPNext (notes to fill in while doing it)

### Settings changed
| Setting | Value | Why |
|---|---|---|
| Company → Enable Perpetual Inventory | On | Required; every stock move posts GL |
| Stock Settings → Pick Serial / Batch Based On | **Expiry** | FEFO: earliest expiry batch auto-picked on DN |
| Stock Settings → Use Serial / Batch Fields | On | Lets rows carry `batch_no`; bundle made on submit |
| Item → Has Batch No / Automatically Create New Batch / Has Expiry Date / Shelf Life | On | Batch + expiry tracking |
| _add the rest as you go_ | | |

### FEFO
With *Pick Serial / Batch Based On = Expiry*, ERPNext's batch auto-selection on Delivery Notes orders available batches by expiry date, so the earliest expiry goes first.

### A4: manual return (1 unit → Returns QC Hold)
- **Documents**: a return Delivery Note (`is_return = 1`, `return_against` = original, qty −1), plus its Serial and Batch Bundle.
- **Stock ledger**: +1 in Returns QC Hold, same batch, incoming rate = the original delivery's outgoing valuation rate.
- **General ledger**: Dr Stock In Hand, Cr Cost of Goods Sold, at that valuation rate.
- **Batch**: the batch delivered on the original line. The return is linked through `dn_detail`, so ERPNext copies the delivered batch.
- **Stock value**: it goes up by the original valuation rate, not the selling rate.

### A5: answers
1. **DN return vs Credit Note with Update Stock**: a return DN reverses only stock and COGS. Revenue and GST stay until a separate credit note is made. A credit note with Update Stock reverses revenue, output GST and stock in one document. For e-commerce that invoices at dispatch, the invoice is the legal document, so the reversal must be a **credit note** (GST). This app still makes a return DN at the gate, as the spec asks, because condition and QC are known at the gate but the refund decision isn't. Finance raises the credit note against the invoice afterwards, without Update Stock.
2. **Why not straight into Main Store**: a returned item may be damaged, opened, tampered with, expired, or simply the wrong item. Once it is in sellable stock, FEFO can ship it to the next customer. That is a quality and regulatory risk for dental consumables. A QC hold keeps it out of sellable stock until someone inspects it.
3. **Perpetual inventory and transfers**: each stock move posts GL entries at valuation. If the two warehouses use **different** stock accounts, a transfer moves value Dr one account and Cr the other. If they share one account, the net GL effect is nil, but the entries are still traceable to the voucher.

## Config vs code (production)
- **Keep in code**: doctypes and permissions, the Delivery Note custom fields our code depends on, the report (as here), and the "lock Delivery Note" behaviour (it belongs in the doctype JS and not as a Client Script, which can be edited or disabled in the UI).
- **Keep as configuration**: the print format layout, the workspace and number card, the Return Reason records, and the Returns Settings warehouse mapping. Business users change these without a deploy.

## Skipped / next
- Per-batch over-return check when one delivery line holds several batches. The check is per line; the scan picks the first delivered batch.
- Returns Settings is a single doctype, so it covers one company. Next step would be a child table keyed by company.
- Uniqueness of AWB is checked in code, not with a DB unique index, so two simultaneous submits could race.
- No serial-number items.
- Credit Note automation after QC.
