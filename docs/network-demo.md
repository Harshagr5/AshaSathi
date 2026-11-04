# Synthetic community network

The base seed creates 180 fictional worker accounts across four villages. Each
village begins with 45 workers. Showcase seeding assigns Hema to Ramgarh, producing
five village assignments while retaining 180 workers.

| Base village | Worker accounts |
|---|---:|
| Khedgaon | 45 |
| Rampur | 45 |
| Sonapur | 45 |
| Ambapara | 45 |

Each additional network worker has 12 assigned people, two historical visits per
person and illustrative appointments. Showcase records add a preceding month of
visits and future appointments for Hema, Rekha and Madhuri. Record totals can grow
through confirmed demonstration interactions; the dataset is not a real caseload
or evidence of adoption.

## Care profiles

Profiles distinguish pregnancy, postnatal mothers, newborns, infants, children,
adolescents, adults and older adults. Dates of birth support age display.
Illustrative gestational weeks are stored for pregnancy profiles. Newborn visits
are constrained to dates after birth, and sample postnatal mother/newborn records
can share a household.

Work types cover maternal and child care, immunization attendance, nutrition,
family-planning counselling access, TB adherence support, NCD follow-up,
sanitation, referral access and reported illness. Appointments and measurements
are fictional examples rather than generated clinical protocols.

## Seeding and access

```bash
python -m scripts.seed_network_demo
python -m scripts.seed_showcase
```

The commands back up the local database before adding records. Stable IDs keep
repeated runs idempotent. Existing source observations, assignments and saved
records are retained. Network seeding is explicit and does not run at application
startup.

Worker endpoints return only the authenticated worker's records. The planner
receives a compact assigned roster. ANM views provide village and worker filters,
care-group filtering and paginated people lists. Full per-person history is fetched
separately from the bounded recent-activity overview.
