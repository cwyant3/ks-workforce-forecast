# Skills layer (O*NET®)

The **Skills** tab (Full Explorer and Executive Narrative modes, Kansas only) joins
national O*NET® occupation ratings to the dashboard's Kansas occupation data. It
is the public, free layer; the planned Lightcast layer adds rows with
`skill_system = "lightcast"` to the same table without view changes.

## Build

```
python fetch_onet.py        # O*NET 31.0 CSV ZIP -> data/onet_cache/, 30.2 Tools Used -> data/onet_manual/,
                            # O*NET-SOC 2019 -> SOC 2018 crosswalk -> crosswalks/onet_soc2019_soc2018.csv
python skill_profile.py     # committed tables in data/outputs/ (add --oes-cache DIR from a worktree)
```

`refresh_dashboard.py` runs both for Kansas. `--sources onet` clears the O*NET
cache. `fetch_onet.py` only warns when the O*NET Center lists a newer release;
raising `ONET_RELEASE` is a reviewed change (release 30.3 restructured the file set).

| Table | Rows | Use |
|---|---:|---|
| `occupation_skill_profile.parquet` | ~400k | Long skill table: O*NET-SOC detail rows (5 domains) + SOC 2018 rollups (skills, knowledge) |
| `onet_occupations.parquet` | 1,016 | Titles, descriptions, SOC, Job Zone, rating date |
| `onet_technology.parquet` | ~73k | Software (31.0, hot/in-demand flags) and tools (30.2 archive) |
| `onet_related.parquet` | 18,460 | O*NET related occupations (similarity, not career moves) |
| `onet_titles.parquet` | ~54k | Job titles for the matcher's title hints |
| `oews_pay_percentiles_s20.parquet` | ~680 | Kansas OEWS annual pay percentiles (career-ladder pay band) |

Rollup to SOC 2018: the `.00` occupation where rated, otherwise the mean of the
rated specialty codes (keeps e.g. Robotics Technicians distinct). Weights use
fixed scales: (Importance − 1)/4 and Level/7; Level is 0 where O*NET marks it
Not Relevant.

## Views and what they mean

All derived figures are computed at run time in `skill_flows.py` and
`skill_tools.py` from committed tables, so they cannot drift from the KDOL,
cohort and OEWS tables they rest on.

- **Skill outlook and flows.** KDOL statewide (2024–2034) or regional (2022–2032)
  projections. A skill counts an occupation where O*NET Importance ≥ 3 (or, as an
  option, by rating intensity). Openings split into exits, transfers and growth
  (they sum to openings). Regional lift = region share ÷ all-region share.
- **Skills at risk.** County retirements (cohort model median) × the county's KDOL
  region exit mix × O*NET. Exposure is retiring workers in occupations where the
  skill matters, not people holding the skill; never add across skills. Counties
  in one region share a ranking. Bases differ: cohort retirements are residents
  60–64; KDOL exits are workplace-based, all ages.
- **Recent trend.** Kansas OEWS 2021–2025 share of jobs in occupations needing the
  skill. Job-mix change only. Pre-2021 years are excluded (SOC 2010 until 2019;
  2020 not on file).
- **Occupation profile, matcher, career ladder, program gap check.** Ported from
  the 2026-12-08 planning prototype. Ladder decisions (Chris, 2026-12-08):
  49-2094.00 is the automation technician; Robotics Technicians (17-3024.01) is an
  offshoot; the top rung is an order-free skill bundle from 17-3024.00, 17-3023.00
  and 49-9012.00 with the Kansas 75th percentile as the pay headline and the 90th
  as headroom. Thresholds and module sizing are placeholders for SME review.
  The electrician ladder is now the "Worked example" mode of the Career ladder view.
- **Career ladder: build into a chosen career** (`SkillSpace.feeders`). Decisions
  (Chris, 2026-12-08):
  - Critical skills are the target's important (3 or more) and distinctive skills,
    top 12 to 20 (slider). Distinctive = ranked by the rating times the skill's
    spread across occupations; skills that two-thirds or more of occupations rate
    important (`common_skills`) are left out. The count is a cap: 44% of rated
    occupations have fewer than 12 such skills, and below 5 (`CRITICAL_FLOOR`,
    analyst choice) the view lists no feeders.
  - O*NET related occupations are the starting point, in both directions (the
    target lists it, or it lists the target).
  - A feeder is in the same or a lower Job Zone (Chris confirmed same-or-lower
    as the default, 2026-12-08; a toggle makes it strictly lower), pays less at the Kansas OEWS median, and has a weighted mean level
    shortfall of at least 0.3 (`FEEDER_GAP_MIN`) across the critical skills.
    Related occupations that fail are labelled Peer (about the same levels) or
    Step beyond (higher Job Zone or higher pay). Where Kansas publishes no pay,
    the role reads "Feeder, pay not checked".
  - Within each role, related occupations sort by O*NET tier (Primary-Short,
    then Primary-Long, then Supplemental), then by coverage (Chris, 2026-12-08).
    Fill-ins have no tier and sort by coverage.
  - Fill-ins: occupations off the related list that pass the same rules and
    cover at least 75% (`FILL_IN_MIN_COVERAGE`) of the critical-skill profile,
    top 10, one per SOC. Skill overlap cannot see licensing barriers (registered
    nurse fill-ins include coroners), so the view says to check them with
    employers and faculty.
  - Coverage = share of the target's critical-skill profile rated important in
    the other occupation, each skill counted up to the target's level and
    weighted by distinctiveness. The 0.3 gap, 75% coverage and floor of 5 are still
    analyst choices awaiting review.

Every O*NET figure is a job-mix (composition) estimate: ratings are national and
fixed at their rating date, so skills changing inside an occupation do not show.
Pasted text in the matcher is matched locally and never sent or stored.

Ranking default (Chris, 2026-12-08): all skills and knowledge by count. Use the
skill-group filter to narrow to knowledge or transferable skills.

## Attribution

`fetch_onet.ONET_ATTRIBUTION` is printed on the tab (CC BY 4.0, USDOL/ETA, with the
modification notice, the crosswalk credit and the 30.2 tools note). Use "O*NET" as
an adjective only.
