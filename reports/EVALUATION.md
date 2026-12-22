# Evaluation report

Local estimates from the supplied `judge_simulator.py` with its rubric unchanged, judged by Groq `openai/gpt-oss-120b` at temperature 0. These are not official challenge scores.

## Result

**79.6% average over all 25 messages, with no failed or placeholder scores. The 85% target was not met.**

Groq's free limit of 100 judge requests a day interrupted the run. 23 scores were saved from the first attempt and the last two were judged later, on the same unchanged messages.

| Dimension | Baseline (19 messages) | Final (25 messages) |
|---|---|---|
| Specificity | 7.21 | 7.60 |
| Category fit | 7.42 | 8.40 |
| Merchant fit | 8.05 | 8.56 |
| Decision quality | 7.26 | 7.64 |
| Engagement compulsion | 6.16 | 7.60 |
| **Average** | **72.2%** | **79.6%** |

On the 19 messages scored in both runs, the average went from 72.2% to 80.3%.

## History

| Run | Messages | Average |
|---|---|---|
| Baseline | 19 | 72.2% |
| Round 1 | 10 | 75.8% |
| Round 2 | 10 | 81.2% |
| Round 3 | 10 | 74.4% |
| Round 4 | 10 | 79.0% |
| Final | 25 of 25 | 79.6% |

Rounds used different messages, so they are not a like-for-like trend.

## Scores by message (out of 50)

| Trigger | Baseline | Final |
|---|---|---|
| trg_001_research_digest_dentists | not scored | 34 |
| trg_002_compliance_dci_radiograph | 42 | 42 |
| trg_003_recall_due_priya | 38 | 41 |
| trg_004_perf_dip_bharat | 40 | 42 |
| trg_005_renewal_due_bharat | not scored | 40 |
| trg_006_festival_diwali | 38 | 39 |
| trg_007_bridal_followup_kavya | 39 | 41 |
| trg_008_curious_ask_studio11 | not scored | 43 |
| trg_009_winback_glamour | 38 | 40 |
| trg_010_ipl_match_delhi | 24 | 40 |
| trg_011_review_theme_late_delivery | 38 | 39 |
| trg_012_milestone_mylari | not scored | 34 |
| trg_013_corporate_thali_planning | 32 | 42 |
| trg_014_seasonal_acquisition_dip_powerhouse | 39 | 36 |
| trg_015_winback_rashmi | 28 | 40 |
| trg_016_kids_yoga_program_drafting | 32 | 37 |
| trg_017_kids_yoga_trial_followup_karthik | 33 | 40 |
| trg_018_supply_atorvastatin_recall | 40 | 42 |
| trg_019_chronic_refill_grandfather | 36 | 45 |
| trg_020_summer_demand_shift | not scored | 39 |
| trg_021_unverified_gbp_sunrise | 38 | 42 |
| trg_022_cde_webinar_dentists | not scored | 42 |
| trg_023_competitor_opened_dentist | 36 | 39 |
| trg_024_perf_spike_zen | 39 | 39 |
| trg_025_dormancy_glamour | 36 | 37 |
