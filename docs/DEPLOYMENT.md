# Deployment

## Environments

| Environment | Branch | Where |
|---|---|---|
| UAT | `develop` | Frappe Cloud, UAT bench group |
| Production | `main` | Frappe Cloud, production bench group |

On Frappe Cloud the branch is set **per bench group**. Every site on a bench group runs the same
code, so keep UAT and production sites on separate bench groups.

Deploying: merge into the branch, then deploy the bench group on Frappe Cloud. The deploy runs
`bench migrate` (patches, fixtures, `after_migrate`). The Vue app is already built in git, so no
extra build step is needed.

## Releases

1. PR `develop` → `main`, CI green, **Create a merge commit**.
2. Tag `vX.Y.Z` on `main` and publish a GitHub release with notes.
3. Deploy the production bench group.

## Setting up a new site

1. Install `chw` then `metta`, and run migrate. This creates roles, print formats, the letter head,
   notifications, pack units and the default billing categories (Staff, Staff Dependent, General).
2. **Stores** (Warehouse):
   - one with type **Central Store** (suppliers deliver here);
   - one active with type **Pharmacy** (billing fails without it);
   - others as needed (Lab, OT, ICU, Ward…).
3. **Items:**
   - Item Groups named exactly **Pharmacy Store**, **General Store**, **Service**;
   - HSN Master records (GST %), Unit of Measure, Item Category;
   - an Item named exactly **`IP-ADMISSION-CHARGE`** (service) for IP admission charges;
   - Item Reorder Levels with `notify_user` for reorder emails.
4. **Clinical masters:** Department, Registration type Master (fee, Kind General/Emergency, Use For
   New/Revisit, one Default per kind), Consultation Type (only if the hospital charges a consultation
   fee at registration; tick "Use Doctor's Fee" when each doctor charges their own), Ward Master and Room
   Master (beds), **Doctor Master** for each doctor (linked to their User, with weekly slots for
   appointments), Corporate Customer and extra Category Price Adjustments if needed.
5. **Lab:** Lab Sample Types, Lab Test Templates (service item, sample type, parameters, ranges, TAT),
   Lab Settings (pay before sample, child age limit, same-person verify, signature, footer).
6. **Suppliers** with an email (for PO and return notifications).
7. **Users and roles** (see [ROLES.md](ROLES.md)).
8. **Theme:** `/hmis/settings` (app name, hospital name, logo, colours).
9. **Print details:** `/hmis/settings` → Print Format (hospital name, logo, address, phone, email). Saving it writes the default Letter Head used by every print and report export.
10. **All hospital settings** are on one screen, `/hmis/settings` (System Manager), one tab each:
    - **Hospital & Print:** hospital name, logo, address, phone, email; which fields each printout shows.
    - **Registration & Visits:** charge registration fee on every visit or the first visit only; also collect a
      consultation fee; emergency hours (empty = Emergency only when picked by hand); staff dependent age;
      who can mark a patient Admitted / Discharged.
    - **Billing:** who makes bills (one counter, or pharmacy and services separately); bill paper and copies;
      charge added on admission; advance-used warning %.
    - **Lab:** child normal ranges age, pay before sample, who may verify, signature name, report footer.
    - **Stock:** expiry email days, "expiring soon" days, who gets the expiry email.
    - **Appearance:** app name, logo and colours.
11. **Email account** set up so notifications and alerts are sent.
