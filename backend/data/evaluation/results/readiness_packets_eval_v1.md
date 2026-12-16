# Readiness packet evaluation v1 (IHSA 2.0 Phase 4)

Run 2026-12-16T20:43:25+00:00 · 17 synthetic packets · rules v2.0

Synthetic, self-authored packets: the numbers show the rules behave as designed on this wording, not accuracy on real packets.

| Metric | Result |
|---|---|
| item accuracy | 100.0% (97/97) |
| missing item recall | 100.0% (8/8) |
| missing item precision | 100.0% (8/8) |
| contradiction precision | 100.0% (8/8) |
| contradiction recall | 100.0% (8/8) |
| evidence link correctness | 100.0% (98/98) |
| next step coverage | 100.0% (32/32) |
| satisfied items without step | 100.0% (65/65) |
| overall status accuracy | 100.0% (17/17) |

| Packet | Docs | Items correct | Contradictions found | Overall (expected) |
|---|---|---|---|---|
| mri_clean | 2 | 6/6 | none | MANUAL_REVIEW_REQUIRED |
| mri_member_number_conflict | 2 | 6/6 | VALUES_DIFFER member_number | MANUAL_REVIEW_REQUIRED |
| mri_missing_npi_and_referral | 1 | 6/6 | none | DOCUMENTATION_INCOMPLETE |
| mri_missing_therapy_duration | 2 | 6/6 | none | DOCUMENTATION_INCOMPLETE |
| mri_referral_dated_after_request | 2 | 6/6 | DATE_ORDER referral_date | MANUAL_REVIEW_REQUIRED |
| mri_service_date_before_request | 2 | 6/6 | DATE_ORDER request_date | MANUAL_REVIEW_REQUIRED |
| mri_form_names_another_procedure | 2 | 6/6 | PROCEDURE_MISMATCH procedure_code | MANUAL_REVIEW_REQUIRED |
| mri_npi_wrong_length | 2 | 6/6 | none | MANUAL_REVIEW_REQUIRED |
| mri_unrecognized_letter_instead_of_referral | 2 | 6/6 | none | MANUAL_REVIEW_REQUIRED |
| mri_two_forms_disagree_on_service_date | 3 | 6/6 | VALUES_DIFFER requested_service_date | MANUAL_REVIEW_REQUIRED |
| pt_clean | 3 | 4/4 | none | MANUAL_REVIEW_REQUIRED |
| pt_note_for_another_member | 3 | 4/4 | VALUES_DIFFER member_number | MANUAL_REVIEW_REQUIRED |
| pt_late_referral_no_note | 2 | 4/4 | none | DOCUMENTATION_INCOMPLETE |
| pt_request_only | 1 | 4/4 | none | DOCUMENTATION_INCOMPLETE |
| cabg_clean | 3 | 7/7 | none | MANUAL_REVIEW_REQUIRED |
| cabg_missing_note_and_therapy | 2 | 7/7 | none | DOCUMENTATION_INCOMPLETE |
| cabg_two_planted_conflicts | 3 | 7/7 | DATE_ORDER referral_date, VALUES_DIFFER member_number | MANUAL_REVIEW_REQUIRED |

Failures: none
