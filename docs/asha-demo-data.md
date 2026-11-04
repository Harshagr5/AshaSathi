# Synthetic care scenarios

The records use invented identities, observations and appointments. Public role
descriptions informed the types of ASHA work, not patient details. Dates and
measurements are illustrative rather than clinical recommendations.

```bash
python -m scripts.seed_demo_data
```

This optional seed adds 24 people, 48 visits, 48 tasks and 10 concern-review entries
to the two initial worker rosters. Stable IDs prevent duplication. Network seeding
also includes these scenarios.

## Scenario coverage

- ANC appointments and birth-preparedness follow-up.
- Postnatal visits and newborn home-care follow-up.
- Immunization-session reminders and attendance support.
- Young-child nutrition and Anganwadi growth-check follow-up.
- Family-planning counselling access.
- TB treatment adherence and facility follow-up support.
- NCD screening-clinic attendance and follow-up.
- Adolescent nutrition and health sessions.
- Household sanitation and safe-water follow-up.
- Referral appointment and transport access.
- Reported illness follow-up.

The examples describe observations, counselling and help accessing services.
Concern flags retain supporting transcript words for ANM review. Diagnoses,
prescriptions and automatically generated treatment plans are outside the scope.

## Language and identity

Hindi and Gujarati aliases accompany names. New-person extraction keeps
introductory phrases, symptoms and household numbers separate from the name.
Missing personal names or household details trigger clarification. Registration
occurs only after the worker confirms the draft.

Spoken and displayed dates use the day, full month name and year in the session
language. Structured dates remain ISO for sorting and retrieval.

## Public role references

- [NIOS: About ASHA](https://asha.nios.ac.in/about-asha.php)
- [NHM: HBNC and HBYC](https://nhm.gov.in/index4.php?lang=1&level=0&lid=760&linkid=491)
- [Central TB Division: Differentiated TB Care, 2025](https://tbcindia.mohfw.gov.in/wp-content/uploads/2025/07/National-Guidance-on-Differential-TB-Care_Final_March-2025-3.pdf)
- [NHM: NCD operational guidelines](https://www.nhm.gov.in/images/pdf/NHM/NHM-Guidelines/Operational_Guidelines_NCDs.pdf)
- [Andhra Pradesh Health: ASHA programme](https://hmfw.ap.gov.in/asha-program.aspx)
