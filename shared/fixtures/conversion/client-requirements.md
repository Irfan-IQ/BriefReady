# Client requirements: Northstar launch

## Scope

- **Mandatory:** A responsive dashboard with export to CSV.
- Optional: dark mode and a keyboard shortcut.
- Do **not** add social login or public profiles.
- The first release must support English, हिन्दी, and 日本語.

## Constraints

- Budget: $12,500 USD (maximum; no recurring fee above €99/month).
- Proposal due: 2027-03-15; launch no later than 2027-04-30.
- Search results must load in <= 2 seconds for 10,000 records.
- Retain audit logs for at least 365 days.

## Acceptance table

| Requirement | Priority | Notes |
| --- | --- | --- |
| CSV export | Must have | Preserve leading zeros in account IDs |
| Offline mode | Must not | Online access is required |

## Nested checklist

1. Authentication
   - Email and password
   - **No** passwordless flow in v1
2. Reporting
   - Weekly summary
   - Include the `account_id` exactly as supplied
