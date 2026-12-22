# Public buyer and supplier research validation

Checked 22 December 2026 UTC. This run covers the six requested scenarios. The [probe output](evidence/public_research_probe_2026-12-22.json) contains exact queries, timestamps, URLs, fetch outcomes and review excerpts. The [probe](../scripts/public_research_probe.py) uses the public HTML search and protected fetch adapters with paid integrations disabled.

Each of the six searches returned five public results. The probe fetched 29 distinct-per-case pages successfully, including independently found seed pages. Search results are capped at three fetches per case before adding seeds. A successful HTTP response does not establish a qualified company. Five pages passed the probe's coarse heuristics, which can match titles or historical statements. The manual findings below take precedence.

## Findings

All links below were checked on 22 December 2026. Statements describe what the companies publish. No independent registry or shipment verification was performed.

| Requested scenario | Public evidence | Limits |
| --- | --- | --- |
| Rice UAE | [Gautam General Trading](https://www.gautamgroup.com/en/) describes UAE rice importing and distribution and lists a Dubai head office. [Shivam General Trading](https://www.shivamuniversal.com/index.html) describes importing Indian rice and gives an Ajman address. Both returned HTTP 200. | Interpreted as potential rice buyers/importers. Neither page proves an open purchase order or current demand. |
| Onions Maharashtra | [Shree Ambe Traders](https://www.shreeambe.in/) lists onion export and supply activity and a Nashik, Maharashtra address. [MJ Farm Fresh](https://mjfarmfresh.com/fresh-indian-onion.html) describes onion exports and lists a Nashik head office. Both returned HTTP 200. | Interpreted as potential onion suppliers. The second page's automated location check was incomplete. Stock and seasonality remain unverified. |
| Agricultural importers Saudi Arabia | [Al Nafea Foods](https://www.alnafeafoods.com/en/index.php) describes Saudi food imports and barley imports through its feeds business. [Saudi Grain Company](https://saudigrain.com/) describes importing feed barley and lists a Jeddah office. Both returned HTTP 200. | The evidence is specific to stated products and business units. The generic agricultural keyword did not produce complete automated matches. No live buying requirement was verified. |
| Rice importers Netherlands | [KRG Asian Food](https://krgasianfood.com/about-us/) lists a Rotterdam address, rice products and direct Indian food imports. Its history specifically mentions rice importing. [Van Sillevoldt Rijst](https://www.euricom.it/EN/COMPANIES/sillevoldt/) is described by parent Euricom as based in Papendrecht and sourcing rice directly. Both returned HTTP 200. | KRG provides the stronger import evidence. The parent page supports rice sourcing for Van Sillevoldt, with limited explicit import evidence. Neither establishes a current rice order. |
| Agricultural exporters India | [Sunita Agri Exports](https://www.sunitaexports.com/company-facts/) describes Indian agricultural exports and a Mumbai office. [Om Shree International](https://omshreegroup.com/) describes Mumbai-based exports of rice, spices and oilseeds. Both returned HTTP 200. | The strict identity/location check missed these pages, including a generic page title. Export credentials and shipment history were not independently verified. |
| Global food wholesalers/distributors | [Kühne + Heitz](https://www.kuhneheitz.com/) describes international frozen-food distribution. [Wanis](https://www.wanis.com/international-delivery) describes supplying wholesalers and distributors in multiple countries. Both returned HTTP 200. [Global Food International](https://globalfoodinternational.com/about/) describes foodservice importing and distribution. | Global refers to international reach. The companies serve different product categories and regions. No specific procurement opportunity or supplier onboarding was verified. |

## Interpretation and limitations

The first two requests did not specify a trade role. This run interpreted UAE rice as buyer/importer discovery and Maharashtra onions as supplier discovery. Searches for the other four used the requested roles. Search results vary over time and are not exhaustive.

The probe's scope and identity checks are heuristics. A matching page title can pass them without proving the claimed business role. The probe strips fetch-wrapper metadata before checking evidence. Manual review also found valid statements spread across headings, paragraphs and addresses that the strict matcher missed. Published contact details were not tested. No outreach, paid APIs, production database access or restricted directory extraction occurred. Native routing and RAG were unchanged.

The focused regression run passed 46 tests with one dependency deprecation warning. Ruff passed for the probe and its dedicated tests.

## Reproduce

From the repository root in PowerShell, set `$env:PYTHONPATH = (Resolve-Path backend).Path`, then run `backend/.venv/Scripts/python.exe scripts/public_research_probe.py --output <local-output-path>`. Results may change. Run `backend/.venv/Scripts/python.exe -m pytest backend/tests/test_public_research_probe.py backend/tests/test_public_lead_search.py backend/tests/test_sourcing_evidence.py -q` for offline regressions.
