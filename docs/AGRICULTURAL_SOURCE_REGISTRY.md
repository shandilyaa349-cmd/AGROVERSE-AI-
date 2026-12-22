# Agricultural source registry

Official-source review retrieved 2026-12-21 (UTC). Dates below refer to review of public documentation, not data refresh dates. Some pages were available through indexed official text; interactive access and API responses were not tested. No datasets were downloaded. Recheck terms and dataset metadata before any integration.

## APEDA / Agri Exchange

- Access: [Agri Exchange](https://agriexchange.apeda.gov.in/) presents export and production reports, market intelligence and trade leads. Some portal functions have sign-in links. No public API contract was verified.
- Rights: [Disclaimer](https://agriexchange.apeda.gov.in/Home/Disclaimer) describes free non-commercial, scientific and educational use and warns commercial use may be copyright-restricted. APEDA does not claim ownership of all material. [Privacy policy](https://agriexchange.apeda.gov.in/Home/Privacy) identifies third-party sources including UN Comtrade, FAO and DGCIS.
- Limit: Treat as reference only for commercial product purposes until the originating rights holder confirms the intended use. Verify figures with the original publication. Do not assume trade leads are verified or licensed for redistribution.

## DGFT / Indian trade statistics

- Access: [DGFT trade data guide](https://content.dgft.gov.in/Website/TTDA.pdf) identifies the Department of Commerce [trade data bank](https://tradestat.commerce.gov.in/eidb/default.asp). [Foreign Trade Policy 2023, section 1.20](https://content.dgft.gov.in/Website/dgftprod/6fa664dd-040d-4e1f-bd94-a0478856be5b/FTP2023_Chapter01.pdf) also identifies [DGCIS](https://www.dgcis.gov.in/) and [NIRYAT](https://niryat.gov.in/). DGFT services may require registration. The guide is a discovery reference and does not establish current endpoint availability.
- Rights: [Trade Intelligence and Analytics terms](https://trade-analytics.commerce.gov.in/public/terms-and-conditions) identify DGCIS as source. Sections 3.2–3.9 allow non-commercial viewing and available downloads subject to source terms. Commercial use and redistribution require prior written authorization unless expressly permitted by the source license or law. Systematic extraction for commercial AI/ML requires authorization. Passive business viewing is permitted. Non-reconstructive transformative analysis may be permissible subject to source licenses.
- Limit: No blanket DGFT data license or public API permission was verified. TIA terms apply to TIA and do not establish rights for every DGFT endpoint. Cite source, period and access date, retain notices and distinguish derived results. Seek written authorization for restricted uses.

## FAOSTAT

- Access: [FAOSTAT](https://faostat.fao.org/) offers free data access and links to bulk downloads and an API developer portal. [FAO API announcement](https://www.fao.org/statistics/highlights-archive/highlights-detail/faostat-launches-a-new-api-developer-portal-to-make-data-access-easier/en) describes filtering and JSON/CSV outputs. No API call or rate limit was verified.
- Rights: [FAO statistical database terms](https://www.fao.org/contact-us/terms/db-terms-of-use/) default to CC BY 4.0 unless metadata or the webpage specifies otherwise, with additional terms. Attribute using the FAO-prescribed citation, including update year, dataset, access date, URL and license. Check third-party restrictions. Terms prohibit misrepresentation, de-anonymization and use for or in conjunction with promotion of a commercial enterprise or its products/services, or implied FAO endorsement.
- Limit: Review the particular dataset and intended presentation before use. CC BY alone does not resolve the additional promotion restriction. Preserve flags, units and reference periods.

## UN Comtrade

- Access: [Comtrade Plus](https://comtradeplus.un.org/) exposes trade exploration and API tools. [Subscription comparison](https://comtrade.un.org/en/subscriptions) lists free registered access with 500 API calls/day, one call/second and up to 100,000 records per Data API call. Bulk and asynchronous API access are premium. These are published limits, subject to change. No account or key was created and no paid service was used.
- Rights: [License agreement, section 5](https://comtrade.un.org/en/license-agreement) applies with or without subscription. Except where expressly permitted by applicable law, copying, automated browsing/downloading, redistribution, publication or commercial exploitation require prior written UN permission. Preserve copyright and authorship notices. Contact comtrade@un.org for permission.
- Limit: Free access and API limits do not grant commercial reuse rights. Do not ingest or republish for the product without confirmed authorization.

## AGMARKNET

- Access: [AGMARKNET](https://agmarknet.gov.in/) is the Ministry of Agriculture market information portal. [Government announcement](https://www.pib.gov.in/PressReleasePage.aspx?PRID=2204750&lang=1&reg=3) describes prices and arrivals and the 2.0 upgrade. The [OGD mandi catalog](https://data.gov.in/catalog/current-daily-price-various-commodities-various-markets-mandi) identifies DMI as contributor and describes daily wholesale minimum, maximum and modal prices from AGMARKNET.
- Rights: No separate portal-wide commercial reuse or automated extraction license was verified. The OGD resource route is subject to the individual resource's license metadata and the OGD terms below. Public visibility alone does not establish permission to scrape or redistribute.
- Limit: Prefer a documented, appropriately licensed OGD resource if its metadata confirms rights. Check market, commodity, variety, unit, observation date and update lag; modal prices are wholesale market observations, not guaranteed offers. No live price or API completeness was verified.

## FSSAI

- Access: [Food law regulations](https://fssai.gov.in/food-law/regulations) provides regulations, amendments and compendia. Check original Gazette notifications and subsequent amendments for legal effect. The [FSSAI digest](https://fssai-digest.fssai.gov.in/about.php) states the Act and official Gazette prevail.
- Rights: [Website policies](https://fssai.gov.in/website-policies) and the [FSSAI regional policy](https://southregion.fssai.gov.in/website-policy.php) describe free reproduction with accurate, non-misleading use and prominent source acknowledgment. Third-party copyright is excluded and requires rights-holder authorization. The regional policy also describes prior permission for inbound website hyperlinks. The main policy page was not readable in the browser tool; the regional policy supplied the text.
- Limit: No regulatory-data API or blanket third-party rights verified. Record notification number, date, amendment status and source. Compendia are reference aids; check the Gazette for authoritative text.

## data.gov.in / Open Government Data India

- Access: [Portal](https://data.gov.in/) hosts catalogs and resources. [Help](https://data.gov.in/help) describes API key generation and API access; [account page](https://data.gov.in/user) indicates a portal API key. Check each resource's access method and metadata. No key was obtained or endpoint tested.
- Rights: [Terms of use](https://data.gov.in/terms-of-use) defer to each dataset's license metadata except where noted and exclude third-party copyright from general reproduction permission. [Government Open Data License India](https://smartcities.data.gov.in/government-open-data-license-india) permits lawful commercial and non-commercial use, adaptation and publication for covered data. Attribute provider, source, license and URL/URI, retain notices and avoid implying endorsement. Excludes personal information, sensitive/non-shareable data, official symbols, other protected IP, military insignia and identity documents. Breach can terminate rights; licenses can be withdrawn for excluded data.
- Limit: Confirm resource-level license and any exceptions before use. The portal does not guarantee data accuracy or continued supply. Do not infer that all linked sites or unpublished resources are covered.

## Review boundary

The separate [HS grounding probe](../tools/agri_finetune/data/hs_grounding_v1.jsonl)
uses paraphrased heading-level examples from [CBIC notification 9/2025](https://courier.cbic.gov.in/ECCS/advisory/2025/NOTIFICATION%20NO.%209_2025-INTEGRATED%20TAX%20%28RATE%29%20-1759486719.pdf),
reviewed 2026-12-21. It is a local evaluation aid. The notification does not
establish current shipment-specific classification or duty. Recheck current
official schedules and applicable reuse terms before commercial ingestion.

This is a source discovery and permissions record. No restricted data, credentials, paid subscriptions, production systems or automated data collection were accessed. No source has been approved here for unrestricted commercial ingestion. Before implementation, record the exact resource URL, owner, license, version, reference period, retrieval date, units and attribution, and resolve any permission gaps with the rights holder.
