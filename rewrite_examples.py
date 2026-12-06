"""Fictional example sentences for the "Ready-to-use rewrite" shown next to every detected claim.

The template (in app.py) says what a company still has to fill in. The EXAMPLE shows the same sentence completed
for an INVENTED company, so a non-expert can see what a good answer looks like. The example has to feel relevant:
a bank should not be shown a bottle of water, nor a supermarket a power plant. So the example is written per
claim topic/type (`key`) and adapted to a sector profile (`profile`) chosen from the scanned company's sector.

Every example is a format string. A profile supplies the words that make it fit the sector ({co}, {site},
{prod} ...); a profile can also replace a whole example (OVERRIDES) where the general wording would not make sense
for that sector (for example "per bottle" for a bank). Everything is invented: no real company or figure.
"""

# ---------------------------------------------------------------------------------------------------------------
# Sector profiles. Tokens: co company, dom web domain, prod / Prod "our oat drinks", thing one named product or
# service, site "our Ghent plant", own_ops what the company runs itself, unit measured unit, pack / Pack packaging
# phrase, mat material, supp suppliers, fleet vehicles, scope what a certificate covers, raw main raw material,
# workers the people the claim is about, generic = one concrete fact for a broad claim.
# ---------------------------------------------------------------------------------------------------------------
PROFILES = {
    'general': dict(Bio='The Nordwind plant-based bottle', bldg='Our Porto factory', co='Nordwind', dom='nordwind.example', prod='our products', Prod='Our products',
        thing='the Nordwind Aqua bottle', site='our Porto factory', own_ops='our own factories', unit='bottle made',
        pack='our shipping boxes', Pack='Our shipping boxes', mat='cardboard', supp='our suppliers',
        fleet='our delivery vans', scope='the products made at our Porto factory', raw='cotton', workers='our factory workers',
        generic='The Nordwind Porto factory cut its packaging waste by 32% between 2022 and 2025. This is measured by weight from waste-collector receipts, applies to the Porto factory only and dates from March 2026. Full details: nordwind.example/waste.'),
    'food': dict(Bio='Our compostable ready-meal trays', bldg='Our Ghent plant', co='Linde Foods', dom='linde.example', prod='our oat drinks', Prod='Our oat drinks',
        thing='the Linde Oat Drink', site='our Ghent plant', own_ops='our plants and dairies', unit='litre of drink made',
        pack='our drink cartons', Pack='Our drink cartons', mat='paper', supp='our farmers and ingredient suppliers',
        fleet='our delivery trucks', scope='the oat drinks made at our Ghent plant', raw='cocoa', workers='our plant workers',
        generic='Linde Foods cut the food waste at its Ghent plant by 24% between 2022 and 2025. This is measured by weight at the end of each production line, applies to the Ghent plant only and dates from March 2026. Full details: linde.example/waste.'),
    'agri': dict(Bio='Our paper feed bags', bldg='Our newest barn', co='Groenhof Farms', dom='groenhof.example', prod='our dairy products', Prod='Our dairy products',
        thing='the Groenhof farm milk', site='our farms', own_ops='our farms and barns', unit='litre of milk produced',
        pack='our milk bottles', Pack='Our milk bottles', mat='glass', supp='our feed suppliers',
        fleet='our milk tankers', scope='the milk produced on our farms', raw='feed soy', workers='our farm workers',
        generic='Groenhof Farms cut the nitrogen losses on its farms by 18% between 2021 and 2025. This is measured with the yearly farm nutrient balance, applies to our own farms only and dates from March 2026. Full details: groenhof.example/nitrogen.'),
    'textile': dict(Bio='Our organic cotton T-shirts', bldg='Our Porto factory', co='Lindhout Apparel', dom='lindhout.example', prod='our jeans', Prod='Our jeans',
        thing='the Lindhout 501 jeans', site='our Porto factory', own_ops='our design studio, stores and warehouse', unit='pair of jeans made',
        pack='our garment bags', Pack='Our garment bags', mat='plastic', supp='our garment factories and fabric mills',
        fleet='our delivery trucks', scope='the jeans made at our Porto factory', raw='cotton', workers='the workers in our garment factories',
        generic='Lindhout Apparel cut the water used to finish one pair of jeans by 35% between 2022 and 2025. This is measured at our finishing plant, applies to that plant only and dates from March 2026. Full details: lindhout.example/water.'),
    'retail': dict(Bio='Our own-brand produce bags', bldg='Our newest store', co='Marktlicht Supermarkets', dom='marktlicht.example', prod='our own-brand products', Prod='Our own-brand products',
        thing='the Marktlicht own-brand coffee', site='our stores', own_ops='our stores and warehouses', unit='square metre of store',
        pack='our own-brand packaging', Pack='Our own-brand packaging', mat='plastic', supp='our own-brand suppliers',
        fleet='our delivery trucks', scope='our own-brand coffee', raw='coffee', workers='our store employees',
        generic='Marktlicht Supermarkets cut the food waste in its stores by 21% between 2022 and 2025. This is measured by weight at store level, applies to our own stores only and dates from March 2026. Full details: marktlicht.example/waste.'),
    'hospitality': dict(Bio='Our hotel restaurant cups and cutlery', bldg='The Zonneduin Seaside hotel', co='Zonneduin Hotels', dom='zonneduin.example', prod='our hotel stays', Prod='Our hotel stays',
        thing='the Zonneduin Seaside hotel', site='our hotels', own_ops='our hotels and restaurants', unit='guest night',
        pack='our single-use items', Pack='Our single-use items', mat='plastic', supp='our food and linen suppliers',
        fleet='our shuttle vans', scope='the Zonneduin Seaside hotel', raw='linen', workers='our hotel staff',
        generic='Zonneduin Hotels cut the water used per guest night by 19% between 2022 and 2025. This is measured with sub-meters in each hotel, applies to our own hotels only and dates from March 2026. Full details: zonneduin.example/water.'),
    'finance': dict(Bio='Our bank cards', bldg='Our head office', co='Noorderbank', dom='noorderbank.example', prod='our investment funds', Prod='Our investment funds',
        thing='the Noorder Renewables Fund', site='our branches', own_ops='our own offices and branches', unit='customer',
        pack='our customer mailings', Pack='Our customer mailings', mat='paper', supp='our suppliers',
        fleet='our company cars', scope='the Noorder Renewables Fund only', raw='the raw materials of the companies we finance', workers='our branch staff',
        generic='The Noorder Renewables Fund invested 62% of its assets in renewable-energy and energy-saving projects at the end of 2025. This is measured on the fund holdings at 31 December 2025 and the selection rules are published. Full details: noorderbank.example/renewables-fund.'),
    'energy': dict(Bio='The hydraulic oil in our wind turbines', bldg='Our new office', co='Brightgrid Energy', dom='brightgrid.example', prod='our electricity', Prod='Our electricity',
        thing='the Brightgrid Wind tariff', site='our power plants', own_ops='our power plants and offices', unit='kWh delivered',
        pack='our customer mailings', Pack='Our customer mailings', mat='paper', supp='our fuel and equipment suppliers',
        fleet='our service vans', scope='the Brightgrid Wind tariff only', raw='solar-panel components', workers='our plant and field staff',
        generic='Brightgrid Energy cut the emissions per kWh it generates by 27% between 2019 and 2025. This is measured from metered fuel use and output at our own power plants, covers those plants only and dates from March 2026. Full details: brightgrid.example/emissions.'),
    'construction': dict(Bio='Our protective site sheets', bldg='The Bouwhof Park apartments', co='Bouwhof', dom='bouwhof.example', prod='our new buildings', Prod='Our new buildings',
        thing='the Bouwhof Park apartments', site='our building sites', own_ops='our building sites and offices', unit='square metre built',
        pack='our site packaging', Pack='Our site packaging', mat='wood', supp='our material suppliers and subcontractors',
        fleet='our site machinery', scope='the Bouwhof Park apartments', raw='concrete and steel', workers='the workers on our building sites',
        generic='Bouwhof cut the construction waste sent to landfill by 41% between 2022 and 2025. This is measured by weight from waste-collector receipts at our own building sites, covers those sites only and dates from March 2026. Full details: bouwhof.example/waste.'),
    'transport': dict(Bio='Our void-fill and parcel tape', bldg='Our newest depot', co='Roadline Logistics', dom='roadline.example', prod='our deliveries', Prod='Our deliveries',
        thing='the Roadline Express service', site='our depots', own_ops='our depots, offices and delivery vehicles', unit='parcel delivered',
        pack='our parcel packaging', Pack='Our parcel packaging', mat='cardboard', supp='our subcontracted carriers',
        fleet='our delivery vehicles', scope='the Roadline Express service', raw='fuel', workers='our drivers and depot staff',
        generic='Roadline Logistics cut the fuel used per parcel delivered by 14% between 2022 and 2025. This is measured from fuel-card data and parcel counts, covers our own vehicles only and dates from March 2026. Full details: roadline.example/fuel.'),
    'manufacturing': dict(Bio='The Ferrum BioFilm packaging film', bldg='Our Genk plant', co='Ferrum Industries', dom='ferrum.example', prod='our products', Prod='Our products',
        thing='the Ferrum X200 component', site='our Genk plant', own_ops='our plants and offices', unit='tonne of product',
        pack='our product packaging', Pack='Our product packaging', mat='plastic', supp='our raw-material suppliers',
        fleet='our trucks', scope='the products made at our Genk plant', raw='metal ore', workers='our plant workers',
        generic='Ferrum Industries cut the energy used per tonne of product at its Genk plant by 16% between 2021 and 2025. This is measured from plant energy meters and output, covers the Genk plant only and dates from March 2026. Full details: ferrum.example/energy.'),
    'digital': dict(Bio='Our customer card kits', bldg='Our newest data centre', co='Cloudhaven', dom='cloudhaven.example', prod='our cloud services', Prod='Our cloud services',
        thing='the Cloudhaven Storage service', site='our data centres', own_ops='our data centres and offices', unit='server hour',
        pack='our hardware shipments', Pack='Our hardware shipments', mat='cardboard', supp='our hardware suppliers',
        fleet='our company cars', scope='the Cloudhaven Storage service', raw='the metals in our hardware', workers='our data-centre and office staff',
        generic='Cloudhaven cut the electricity used per server hour in its data centres by 17% between 2022 and 2025. This is measured from meter readings and server logs, covers our own data centres only and dates from March 2026. Full details: cloudhaven.example/energy.'),
    'services': dict(Bio='The cups and cutlery in our offices', bldg='Our head office', co='Alder Services', dom='alder.example', prod='our services', Prod='Our services',
        thing='the Alder advisory service', site='our offices', own_ops='our offices and business travel', unit='employee',
        pack='our printed reports', Pack='Our printed reports', mat='paper', supp='our suppliers',
        fleet='our company cars', scope='our offices', raw='the products we buy', workers='our employees',
        generic='Alder Services cut its business-travel emissions per employee by 23% between 2022 and 2025. This is measured from travel bookings and fuel records, covers our own employees only and dates from March 2026. Full details: alder.example/travel.'),
    'waste': dict(Bio='Our compost from garden and food waste', bldg='Our newest sorting plant', co='Renova Recycling', dom='renova.example', prod='our recycled materials', Prod='Our recycled materials',
        thing='the Renova recycled plastic granulate', site='our sorting plants', own_ops='our sorting plants and trucks', unit='tonne of waste processed',
        pack='our bulk bags', Pack='Our bulk bags', mat='plastic', supp='our waste suppliers',
        fleet='our collection trucks', scope='our recycled plastic granulate', raw='collected waste', workers='our sorting-plant workers',
        generic='Renova Recycling turned 78% of the plastic waste it collected into recycled granulate in 2025, the rest was burned for energy. This is measured by weight at our own sorting plants and dates from March 2026. Full details: renova.example/results.'),
}

# ---------------------------------------------------------------------------------------------------------------
# General examples (format strings). Used by every profile unless the profile has an override below.
# ---------------------------------------------------------------------------------------------------------------
EXAMPLES = {
    # --- environmental claim types / topics
    'neutral': '"{co} cut its greenhouse-gas emissions by 28% between 2019 and 2025, covering {own_ops} and the energy we buy, calculated with the GHG Protocol. Separately, we fund the Delta Forest Restoration project (12,000 tonnes CO2e in 2025). This is a contribution and is not deducted from our emissions. Details: {dom}/climate."',
    'emissions': '"{co} cut its greenhouse-gas emissions by 28% between 2019 and 2025. This covers {own_ops} and the energy we buy, and is calculated with the GHG Protocol. Target: 50% by 2030. Details: {dom}/climate."',
    'label': '"{co} holds Green Choice certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers {scope}. Check it at certico.example/register."',
    'recycl': '"40% of the {mat} in {pack} is recycled material from household waste, checked against the Global Recycled Standard. {Pack} can be recycled through household collection in Belgium and the Netherlands."',
    'generic': '"{generic}"',
    'default': '"{generic}"',
    'future_climate': '"We aim to cut our greenhouse-gas emissions by 50% by 2030, compared with 2019, covering {own_ops} and the energy we buy. Interim target: 25% by 2027. Offsets do not count towards this target. The plan, with its steps and the budget set aside, is published at {dom}/plan, and an independent third-party expert checks our progress every year and publishes the findings."',
    'future_energy': '"We aim to use 100% renewable electricity at {site} by 2028, up from 46% in 2025. Interim target: 75% by 2026. The plan, with the contracts and investments set aside, is published at {dom}/plan, and an independent third-party expert checks our progress every year and publishes the findings."',
    'future_waste': '"We aim to recycle 90% of the waste from {site} by 2028, up from 78% in 2025, counted by weight. Interim target: 85% by 2026. The plan, with its steps and the budget set aside, is published at {dom}/plan, and an independent third-party expert checks our progress every year and publishes the findings."',
    'future_packaging': '"We aim to make 100% of {pack} recyclable by 2028, up from 62% in 2025 (by weight). Interim target: 80% by 2026. The plan, with its steps and the budget set aside, is published at {dom}/plan, and an independent third-party expert checks our progress every year and publishes the findings."',
    'future_supplier': '"We aim to cut the emissions from the goods and services we buy (scope 3, category purchased goods and services) by 25% by 2030, compared with 2023, covering our 40 largest suppliers (68% of our purchasing spend). Interim target: 10% by 2027. The plan, with its steps and the budget set aside, is published at {dom}/plan, and an independent third-party expert checks our progress every year and publishes the findings."',
    'future_transport': '"We aim for 60% of the kilometres driven by {fleet} to be emission-free by 2029, up from 35% in 2025. Interim target: 45% by 2027. The plan, with the vehicles and charging points we will buy, is published at {dom}/plan, and an independent third-party expert checks our progress every year and publishes the findings."',
    'product': '"{product_generic}"',
    'legal': '"{Prod} contain none of the substances that EU law restricts, as the law requires. This is a legal minimum, not an extra sustainability benefit."',
    'absolute': '"95% of {pack} (by weight) can be recycled through normal household collection in Belgium and the Netherlands, based on the EN 13430 recyclability test. This does not apply to labels and closures."',
    'comparative': '"{Thing} causes 18% less CO2 per {unit} than the 2022 version, based on an independent life-cycle study by GreenLab (May 2026). The comparison covers production and transport, not use. Full data: {dom}/study."',
    'future': '"We aim to cut our greenhouse-gas emissions by 50% by 2030, compared with 2019. The main steps are: renewable electricity for {own_ops} by 2027 and a switch to electric vehicles for {fleet} by 2029. The plan is published at {dom}/plan, and an independent third-party expert checks our progress every year and publishes the findings."',
    'visual': '"The Green Leaf badge shows that {co} holds Green Choice certificate number 12345 from Certico Audit. The certificate covers {scope}. The criteria are explained at certico.example/criteria."',
    'supplier': '"We work with {supp} to cut emissions in the supply chain through dialogue and pilot projects. In 2025, 30% of our purchasing spend went to suppliers taking part in this work, up from 18% in 2023. Target: 70% by 2030. Progress: {dom}/suppliers."',
    'energy': '"In 2025, 100% of the electricity used at {site} came from wind power bought through guarantees of origin. Our total energy use there was 4.2 GWh, 9% lower than in 2022. Details: {dom}/energy."',
    'water': '"In 2025 {site} used 3.1 litres of water per {unit}, 22% less than in 2022. The water comes from the municipal supply, and we clean it on site before it is discharged. Details: {dom}/water."',
    'waste': '"In 2025, 78% of the waste from {site} was recycled and 2% went to landfill, out of 640 tonnes in total, counted by weight from waste-collector receipts. Target: 90% recycled by 2028. Details: {dom}/waste."',
    'packaging': '"In 2025, {pack} contained 85% recycled {mat} (by weight), confirmed by the recycled-content certificate of our packaging supplier. This does not cover labels and closures. Details: {dom}/packaging."',
    'transport': '"In 2025, 35% of the kilometres driven by {fleet} in Belgium were electric, measured from vehicle logs. Emissions from our transport were 1,900 tonnes CO2e, 12% lower than in 2022. Details: {dom}/transport."',
    'biodiversity': '"On company land near {site} we restored 120 hectares of native habitat between 2021 and 2025. The effect is measured by yearly counts of bird and plant species, checked by an independent ecology institute. Details: {dom}/nature."',
    'biodegradable': '"{Bio} breaks down fully within 12 weeks in industrial composting, tested to EN 13432. It is not suitable for home composting; dispose of it in the food-waste bin. Details: {dom}/compost."',
    'materials': '"{Prod} contain no PFAS or phthalates, confirmed by an independent laboratory test in April 2026. This applies to the range sold under the {co} brand. Details: {dom}/materials."',
    'sourcing': '"In 2025, 82% of our {raw} came from sources certified to the Responsible Sourcing Standard and traced back to the farm or mine, checked by independent audits. The other 18% is covered by a supplier improvement plan. Details: {dom}/sourcing."',
    'durability': '"{Thing} is designed to last at least 10 years of normal use, tested in the {co} lifetime test. We guarantee spare parts for 10 years and offer repairs at {dom}/repair."',
    'buildings': '"{bldg} has energy label A, issued by an accredited assessor in 2025. Its measured energy use is 62 kWh per m² per year, 40% below the average for comparable buildings in Belgium. Details: {dom}/energy-label."',
    'finance': '"The {co} Renewables Fund is classified as an SFDR Article 8 fund. At the end of 2025, 62% of its assets were invested in renewable-energy and energy-saving projects. The selection rules and the full holdings are published at {dom}/renewables-fund."',
    # --- social claim types / topics
    'forced': '"To prevent forced labour in our {raw} supply chain, we trace the {raw} back to its origin, assess the risks with the OECD due-diligence method and have a written process to put things right if a problem is found. Last reviewed on 15 May 2026. Full policy: {dom}/forced-labour."',
    'supply': '"86% of our first-tier suppliers, together supplying 92% of our purchases, were audited against the amfori BSCI standard in 2025. 41 of the 47 problems found were fixed by year-end. Full data: {dom}/suppliers."',
    'human': '"To respect human rights among {workers}, we interview them every year to find the biggest risks, offer a confidential reporting line at {dom}/report and commit to put things right where harm is found. We review this every year; last review: 10 March 2026."',
    'safety': '"At {site} we recorded 2.1 accidents per 1,000,000 hours worked in 2025, measured with the ISO 45001 safety system and checked by an external auditor. This does not include temporary contractors."',
    'diversity': '"38% of senior management positions are held by women as of 31 December 2025, measured by headcount across the whole company. Full breakdown: {dom}/diversity."',
    'aspirational': '"Since 2020 we have reduced accidents at {site} by 45%. We now aim for zero lost-time accidents by 2028, and report progress each year in our sustainability report."',
    'community': '"In 2025, our {co} Neighbours programme reached 1,200 residents in three villages near {site}. This is measured by yearly attendance records. Full report: {dom}/neighbours."',
    'default_social': '"In 2025, 100% of {workers} were covered by a collective labour agreement, confirmed by the national labour inspectorate (letter dated February 2026). Evidence: {dom}/labour."',
    'childlabour': '"To prevent child labour in our {raw} supply chain, we verify workers\' ages at supplier sites, carry out 12 audits a year at our largest suppliers, and have a written process to remove any child from work and support them. Last reviewed: 15 May 2026. Details: {dom}/child-labour."',
    'wage': '"In 2025, 94% of our own employees earned at least a living wage, defined by the Anker method for their region. For the other 6% we are raising pay by 1 January 2027. Details: {dom}/wages."',
    'unions': '"100% of {workers} are covered by a collective labour agreement, as of 31 December 2025. They can join a union without penalty, confirmed by the national labour inspectorate. Details: {dom}/labour."',
    'training': '"In 2025, 82% of our employees took part in the {co} Academy, on average 14 hours each. The training covers safety, the tools they work with and first aid. Take-up is measured from attendance records. Details: {dom}/academy."',
}

# Whole-sentence replacements for a sector where the general wording would not make sense.
OVERRIDES = {
    'finance': {
        'future_climate': '"We aim to cut the emissions of our loan portfolio by 40% by 2030, compared with 2022, covering our corporate loans. Interim target: 20% by 2026. Offsets do not count towards this target. The plan, with its steps and the budget set aside, is published at {dom}/plan, and an independent third-party expert checks our progress every year and publishes the findings."',
        'neutral': '"{co} cut the greenhouse-gas emissions of its own offices and branches by 31% between 2019 and 2025, calculated with the GHG Protocol. Emissions from the loans and investments we finance are reported separately. We also fund the Delta Forest Restoration project; this is a contribution and is not deducted from our emissions. Details: {dom}/climate."',
        'emissions': '"{co} cut the greenhouse-gas emissions of its own offices and branches by 31% between 2019 and 2025, calculated with the GHG Protocol. Emissions from the loans and investments we finance are reported separately. Target: a 40% cut in financed emissions by 2030. Details: {dom}/climate."',
        'label': '"The {co} Renewables Fund carries the Green Finance Label, awarded by Certico Audit under certificate number 12345 and valid until 31 March 2027. It covers this fund only. Check it at certico.example/register."',
        'legal': '"Our funds meet the disclosure rules of the EU Sustainable Finance Disclosure Regulation, as the law requires. This is a legal minimum, not a sign of extra sustainability performance."',
        'absolute': '"At least 90% of the assets of the {co} Renewables Fund are invested in companies that meet the fund\'s published exclusion and selection rules. The remaining 10% is cash and hedging. Details: {dom}/renewables-fund."',
        'comparative': '"The {co} Renewables Fund has a 35% lower carbon intensity (tonnes CO2e per million euro of revenue) than its reference index, measured on 31 December 2025 with data from a named data provider. Full data: {dom}/renewables-fund."',
        'future': '"We aim to cut the emissions of our loan portfolio by 40% by 2030, compared with 2022. The main steps are: no new financing for coal by 2026 and a transition plan for each of our 20 largest corporate customers by 2027. The plan is published at {dom}/plan, and an independent third-party expert checks our progress every year and publishes the findings."',
        'visual': '"The Green Leaf badge on our funds means the fund is certified under the Green Finance Label, awarded by Certico Audit. The criteria are explained at certico.example/criteria."',
        'energy': '"In 2025, 100% of the electricity used in our offices and branches came from wind power bought through guarantees of origin. Our total energy use was 6.8 GWh, 11% lower than in 2022. Details: {dom}/energy."',
        'water': '"In 2025 our offices used 9 litres of water per employee per day, 15% less than in 2022, measured from the building meters. Details: {dom}/water."',
        'waste': '"In 2025, 85% of the waste from our offices and branches was recycled, out of 210 tonnes in total, counted from waste-collector receipts. Target: 90% by 2028. Details: {dom}/waste."',
        'packaging': '"100% of the paper in our customer mailings is recycled paper, confirmed by the supplier\'s certificate. Statements are sent digitally by default. Details: {dom}/paper."',
        'transport': '"In 2025, 60% of our company cars were electric, and business travel emissions were 1,100 tonnes CO2e, 18% lower than in 2022, measured from travel bookings and fuel cards. Details: {dom}/travel."',
        'biodiversity': '"The {co} Nature Fund invested 12 million euro in the restoration of 800 hectares of wetland between 2022 and 2025. The effect is measured by yearly species counts, checked by an independent ecology institute. Details: {dom}/nature-fund."',
        'biodegradable': '"Our bank cards are made from recycled plastic and can be returned at any branch for recycling. Details: {dom}/cards."',
        'materials': '"The {co} Renewables Fund does not invest in companies that earn more than 5% of their revenue from coal, tar sands or controversial weapons. The exclusion list is published at {dom}/exclusions."',
        'sourcing': '"The {co} Renewables Fund only invests in companies that publish how they source their key raw materials, and we engaged with 15 of them on this in 2025. The engagement results are published at {dom}/engagement."',
        'durability': '"Our branch buildings are built to last at least 40 years and we renovate them instead of replacing them. In 2025 we renovated 12 branches, which avoided an estimated 3,400 tonnes of CO2e compared with new construction. Details: {dom}/buildings."',
        'supplier': '"We work with our largest suppliers to cut the emissions of the services we buy through dialogue and pilot projects. In 2025, 30% of our purchasing spend went to suppliers with their own climate targets, up from 18% in 2023. Target: 70% by 2030. Progress: {dom}/suppliers."',
        'forced': '"To prevent forced labour in the companies we finance, we screen new corporate loans against a list of high-risk sectors, assess the risks with the OECD due-diligence method and have a written process for escalating a case to the customer. Last reviewed on 15 May 2026. Full policy: {dom}/forced-labour."',
        'supply': '"86% of our first-tier suppliers, together covering 92% of our purchases, were assessed against the EcoVadis sustainability rating in 2025. 41 of the 47 problems found were fixed by year-end. Full data: {dom}/suppliers."',
        'childlabour': '"To prevent child labour in the companies we finance, we screen new corporate loans against a list of high-risk sectors, require customers in those sectors to show their age-verification checks, and escalate each case to the customer. Last reviewed: 15 May 2026. Details: {dom}/child-labour."',
        'safety': '"At our branches we recorded 0.4 accidents per 1,000,000 hours worked in 2025, measured with the ISO 45001 safety system and checked by an external auditor. This does not include temporary contractors."',
        'recycl': '"40% of the paper we use in our offices and customer mailings is recycled paper from household waste, checked against the Recycled Paper Standard. This does not cover documents printed by third parties."',
        'default': '"{generic}"',
    },
    'energy': {
        'future_energy': '"We aim to generate 80% of the electricity we sell from wind and solar by 2030, up from 46% in 2025. Interim target: 60% by 2027. The plan, with the wind and solar parks we will build and the budget set aside, is published at {dom}/plan, and an independent third-party expert checks our progress every year and publishes the findings."',
        'label': '"The {co} Wind tariff holds Green Choice certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers this tariff only. Check it at certico.example/register."',
        'legal': '"Our power plants stay within the emission limits in their environmental permits, as the law requires. This is a legal minimum, not an extra sustainability benefit."',
        'absolute': '"100% of the electricity sold under the {co} Wind tariff in 2025 was matched hour by hour with wind power generated in Belgium, checked by an independent auditor. This applies to this tariff only. Details: {dom}/wind-tariff."',
        'comparative': '"The electricity from our wind farms causes 92% less CO2 per kWh than the Belgian average grid mix, measured over the full life cycle in a study by GreenLab (May 2026). Full data: {dom}/study."',
        'energy': '"In 2025, 46% of the electricity we generated came from wind and solar, 38% from gas and 16% from nuclear. The remainder of the electricity we sold was bought on the market, so the mix of what we supply is published separately. Details: {dom}/mix."',
        'water': '"In 2025 our gas plants used 0.4 m³ of cooling water per MWh generated, 12% less than in 2022. The water is taken from the canal and returned at a maximum 3°C above the intake temperature, as measured at the outlet. Details: {dom}/water."',
        'waste': '"In 2025, 92% of the waste from our power plants was recycled or reused, out of 1,800 tonnes in total, counted from waste-collector receipts. Target: 95% by 2028. Details: {dom}/waste."',
        'packaging': '"The meters we install are packed in 100% recycled cardboard, confirmed by the supplier\'s certificate. Details: {dom}/packaging."',
        'transport': '"In 2025, 55% of our service vans were electric and the vans\' emissions were 480 tonnes CO2e, 20% lower than in 2022, measured from fuel cards and charging data. Details: {dom}/transport."',
        'biodiversity': '"At our wind farm in Ostend we installed bird-detection systems that pause the turbines when large flocks approach. Since 2023 this has cut bird collisions by 70%, counted by an independent ecology institute. Details: {dom}/birds."',
        'sourcing': '"In 2025, 100% of the biomass we burned came from forests certified under a recognised scheme and traced back to the forest, checked by independent audits. Details: {dom}/biomass."',
        'durability': '"Our wind turbines are designed to run for at least 25 years and we refurbish their key parts when they wear out. 85% of the material of a turbine can be reused or recycled. Details: {dom}/turbines."',
        'buildings': '"Our new office has energy label A, issued by an accredited assessor in 2025. Its measured energy use is 58 kWh per m² per year, 40% below the average for comparable offices in Belgium. Details: {dom}/office."',
        'finance': '"In 2025 we issued a bond of 500 million euro under the EU Green Bond Standard. 100% of the proceeds finance new wind and solar parks, and we publish a yearly report on how the money was used, checked by an external auditor. Details: {dom}/bond."',
        'materials': '"The cables we install contain no PFAS or lead, confirmed by an independent laboratory test in April 2026. This applies to cables sold under the {co} brand. Details: {dom}/materials."',
        'biodegradable': '"The hydraulic oil in our wind turbines is a biodegradable oil that breaks down by at least 60% within 28 days, tested to the OECD 301B test. Used oil is collected for recycling. Details: {dom}/oil."',
        'neutral': '"{co} cut the greenhouse-gas emissions of its own power plants and offices by 28% between 2019 and 2025, calculated with the GHG Protocol. Separately, we fund the Delta Forest Restoration project; this is a contribution and is not deducted from our emissions. Details: {dom}/climate."',
        'emissions': '"{co} cut the greenhouse-gas emissions of its own power plants and offices by 28% between 2019 and 2025, calculated with the GHG Protocol. Target: 50% by 2030. Details: {dom}/climate."',
        'recycl': '"40% of the steel in our new turbine towers is recycled steel, checked against the Global Recycled Standard. Towers can be recycled at the end of their life. Details: {dom}/recycling."',
        'forced': '"To prevent forced labour in our solar-panel supply chain, we trace the panels back to the factory and the polysilicon to its origin, assess the risks with the OECD due-diligence method and have a written process to put things right if a problem is found. Last reviewed on 15 May 2026. Full policy: {dom}/forced-labour."',
        'childlabour': '"To prevent child labour in our solar-panel supply chain, we verify workers\' ages at supplier factories, carry out 12 audits a year at our largest suppliers, and have a written process to remove any child from work and support them. Last reviewed: 15 May 2026. Details: {dom}/child-labour."',
        'community': '"In 2025, our {co} Neighbours fund paid 400,000 euro to the 12 villages around our wind farms, reaching 6,500 residents through local projects chosen by a resident committee. Full report: {dom}/neighbours."',
    },
    'digital': {
        'label': '"{co} holds Green Choice certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers our two data centres in Belgium. Check it at certico.example/register."',
        'legal': '"Our data centres meet the energy-efficiency reporting duties of the EU Energy Efficiency Directive, as the law requires. This is a legal minimum, not an extra sustainability benefit."',
        'absolute': '"100% of the electricity used in our data centres in Belgium in 2025 came from wind and solar power, bought through guarantees of origin and matched monthly. This does not include our offices abroad. Details: {dom}/energy."',
        'comparative': '"Our cloud storage uses 30% less electricity per terabyte stored than our 2022 platform, measured from meter readings and storage logs in our own data centres. The comparison covers the data centres only, not customers\' devices. Full data: {dom}/study."',
        'water': '"In 2025 our data centres used 0.25 litres of water per kWh of IT load, 20% less than in 2022, measured with sub-meters. Details: {dom}/water."',
        'waste': '"In 2025, 90% of the electronic equipment we retired was reused or recycled, out of 38 tonnes in total, counted from the recycler\'s receipts. Target: 95% by 2028. Details: {dom}/e-waste."',
        'packaging': '"100% of the cardboard in our hardware shipments is recycled, confirmed by the supplier\'s certificate. This does not cover the foam inserts. Details: {dom}/packaging."',
        'transport': '"In 2025, 50% of our company cars were electric, and business travel emissions were 640 tonnes CO2e, 22% lower than in 2022, measured from travel bookings and fuel cards. Details: {dom}/travel."',
        'biodiversity': '"The land around our data centre in Ghent is managed as a native meadow, a total of 6 hectares since 2022. Yearly plant and insect counts, checked by an independent ecology institute, show a 60% rise in species. Details: {dom}/nature."',
        'recycl': '"30% of the servers we use were bought refurbished, checked against the manufacturer\'s refurbishment standard. Retired servers are resold or recycled. Details: {dom}/hardware."',
        'sourcing': '"In 2025, 70% of the metals in our new servers were traced back to smelters that are audited under the Responsible Minerals Assurance Process, checked by independent audits. Details: {dom}/minerals."',
        'durability': '"Our servers are designed to be used for at least 7 years, 2 years longer than the industry average, and we guarantee spare parts for that period. Details: {dom}/hardware."',
        'buildings': '"Our newest data centre has the BREEAM rating Excellent, assessed by an independent assessor in 2025. Its measured power usage effectiveness (PUE) is 1.2. Details: {dom}/datacentre."',
        'materials': '"The hardware we sell contains no lead, mercury or cadmium above legal limits, confirmed by an independent laboratory test in April 2026. This applies to the {co} branded range. Details: {dom}/materials."',
        'biodegradable': '"Our customer card kits are made of cardboard and can be composted. Details: {dom}/cards."',
        'finance': '"In 2025 we issued a bond of 100 million euro under the EU Green Bond Standard. 100% of the proceeds finance renewable-energy purchase contracts for our data centres, and we publish a yearly report on how the money was used. Details: {dom}/bond."',
        'forced': '"To prevent forced labour in our hardware supply chain, we trace key components back to the factory, assess the risks with the OECD due-diligence method and have a written process to put things right if a problem is found. Last reviewed on 15 May 2026. Full policy: {dom}/forced-labour."',
        'childlabour': '"To prevent child labour in our hardware supply chain, we verify workers\' ages at supplier factories, carry out 12 audits a year at our largest suppliers, and have a written process to remove any child from work and support them. Last reviewed: 15 May 2026. Details: {dom}/child-labour."',
        'supply': '"86% of our hardware suppliers, together supplying 92% of our purchases, were audited against the Responsible Business Alliance code in 2025. 41 of the 47 problems found were fixed by year-end. Full data: {dom}/suppliers."',
        'safety': '"At our data centres we recorded 0.8 accidents per 1,000,000 hours worked in 2025, measured with the ISO 45001 safety system and checked by an external auditor. This does not include temporary contractors."',
    },
    'services': {
        'label': '"{co} holds Green Choice certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers our offices in Belgium. Check it at certico.example/register."',
        'legal': '"Our offices meet the energy-performance rules of the Flemish building code, as the law requires. This is a legal minimum, not an extra sustainability benefit."',
        'absolute': '"100% of the electricity used in our offices in 2025 came from wind and solar power, bought through guarantees of origin. This does not include the offices of our subcontractors. Details: {dom}/energy."',
        'comparative': '"Our remote-meeting option causes 80% less CO2 per attendee than the same meeting held in person with average travel, based on our own calculation method published at {dom}/study (May 2026). The comparison covers travel only."',
        'water': '"In 2025 our offices used 9 litres of water per employee per day, 15% less than in 2022, measured from the building meters. Details: {dom}/water."',
        'waste': '"In 2025, 85% of the waste from our offices was recycled, out of 40 tonnes in total, counted from waste-collector receipts. Target: 90% by 2028. Details: {dom}/waste."',
        'packaging': '"100% of the paper in our printed reports is recycled paper, confirmed by the supplier\'s certificate. Reports are sent digitally by default. Details: {dom}/paper."',
        'transport': '"In 2025, 60% of our company cars were electric, and business travel emissions were 380 tonnes CO2e, 23% lower than in 2022, measured from travel bookings and fuel cards. Details: {dom}/travel."',
        'biodiversity': '"For every 100 hours of work we bill, we fund the planting of one native tree in Flanders through a local partner, which is 1,150 trees planted between 2023 and 2025, counted by the partner. Details: {dom}/trees."',
        'recycl': '"40% of the paper we use in our offices is recycled paper from household waste, checked against the Recycled Paper Standard. This does not cover documents printed by customers."',
        'sourcing': '"In 2025, 80% of the office furniture we bought carried a recognised wood certificate and was traced to the forest, checked by the supplier\'s audit report. Details: {dom}/furniture."',
        'durability': '"Our office furniture is guaranteed for 10 years and we repair rather than replace. In 2025 we repaired 120 items. Details: {dom}/furniture."',
        'buildings': '"Our head office has energy label A, issued by an accredited assessor in 2025. Its measured energy use is 62 kWh per m² per year, 40% below the average for comparable offices in Belgium. Details: {dom}/office."',
        'materials': '"The cleaning products used in our offices contain no solvents or chlorine bleach, confirmed by the supplier\'s safety data sheets and an independent laboratory test in April 2026. Details: {dom}/cleaning."',
        'biodegradable': '"The cups and cutlery in our offices are made of compostable material tested to EN 13432 and are collected in the food-waste bin. Details: {dom}/compost."',
        'finance': '"Our pension plan invests 100% of its assets in funds that apply published sustainability rules, with the full list of funds at {dom}/pension."',
        'forced': '"To prevent forced labour in our own purchases, we ask our suppliers of cleaning, catering and IT equipment to sign our code of conduct, check the riskiest ones with the OECD due-diligence method and have a written process to put things right if a problem is found. Last reviewed on 15 May 2026. Full policy: {dom}/forced-labour."',
        'childlabour': '"To prevent child labour in our purchases, we ask our suppliers of IT equipment and uniforms to sign our code of conduct, verify workers\' ages at the riskiest suppliers and have a written process to remove any child from work and support them. Last reviewed: 15 May 2026. Details: {dom}/child-labour."',
        'safety': '"In our offices we recorded 0.2 accidents per 1,000,000 hours worked in 2025, measured with the ISO 45001 safety system. This does not include temporary contractors."',
        'supply': '"86% of our suppliers, together covering 92% of our purchases, were assessed against the EcoVadis sustainability rating in 2025. 41 of the 47 problems found were fixed by year-end. Full data: {dom}/suppliers."',
    },
    'hospitality': {
        'label': '"{co} holds Green Choice certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers the Zonneduin Seaside hotel. Check it at certico.example/register."',
        'legal': '"Our kitchens meet the food-hygiene rules set by the Belgian food safety agency, as the law requires. This is a legal minimum, not an extra sustainability benefit."',
        'comparative': '"A guest night at the Zonneduin Seaside hotel causes 22% less CO2 than a guest night at our 2022 hotel, based on an independent study by GreenLab (May 2026). The comparison covers energy, water and food, not guest travel. Full data: {dom}/study."',
        'water': '"In 2025 our hotels used 148 litres of water per guest night, 19% less than in 2022. The figure is measured with sub-meters in each hotel. Details: {dom}/water."',
        'waste': '"In 2025, 74% of the waste from our hotels was recycled or composted and 3% went to landfill, out of 310 tonnes in total, counted from waste-collector receipts. Target: 85% by 2028. Details: {dom}/waste."',
        'packaging': '"In 2025 we replaced 100% of single-use plastic bottles and mini toiletries in our hotels with refillable dispensers, which avoids about 600,000 single-use items a year. Details: {dom}/packaging."',
        'transport': '"In 2025, 70% of the kilometres driven by our shuttle vans were electric, measured from vehicle logs. Guests who arrive by train get a 10% discount; 28% of guests used it. Details: {dom}/transport."',
        'biodiversity': '"The garden of our Seaside hotel is managed as native dune vegetation, 3 hectares since 2022. Yearly counts of plants and insects, checked by an independent ecology institute, show a 40% rise in species. Details: {dom}/nature."',
        'sourcing': '"In 2025, 62% of the food and drink we bought was local (from within 100 km) or certified organic, measured from our purchase invoices. Details: {dom}/food."',
        'durability': '"Our bed linen and towels are designed to last 200 washes and we repair and re-use them. In 2025 we kept 18,000 items in use instead of replacing them. Details: {dom}/linen."',
        'buildings': '"The Zonneduin Seaside hotel has the BREEAM rating Very Good, assessed by an independent assessor in 2025. Its measured energy use is 150 kWh per m² per year. Details: {dom}/hotel."',
        'finance': '"In 2025 we issued a bond of 25 million euro under the EU Green Bond Standard. 100% of the proceeds finance energy-saving renovations of our hotels, and we publish a yearly report on how the money was used. Details: {dom}/bond."',
        'biodegradable': '"The cups and cutlery in our hotel restaurants are made of compostable material tested to EN 13432 and are collected in the food-waste bin. They are not suitable for home composting. Details: {dom}/compost."',
        'materials': '"The soap, shampoo and cleaning products in our hotels contain no microplastics or phosphates, confirmed by the supplier\'s ingredient lists and an independent laboratory test in April 2026. Details: {dom}/products."',
        'recycl': '"40% of the plastic in our single-use items is recycled material from household waste, checked against the Global Recycled Standard. They can be recycled through household collection in Belgium and the Netherlands."',
        'safety': '"In our hotels we recorded 3.2 accidents per 1,000,000 hours worked in 2025, measured with the ISO 45001 safety system and checked by an external auditor. This does not include temporary contractors."',
        'forced': '"To prevent forced labour in our linen and cleaning supply chain, we trace the linen back to the laundry and the mill, assess the risks with the OECD due-diligence method and have a written process to put things right if a problem is found. Last reviewed on 15 May 2026. Full policy: {dom}/forced-labour."',
        'wage': '"In 2025, 100% of our own hotel staff earned at least the sector minimum and 91% earned at least a living wage, defined by the Anker method for their region. For the others we are raising pay by 1 January 2027. Details: {dom}/wages."',
    },
    'construction': {
        'label': '"{co} holds Green Choice certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers the Bouwhof Park apartments. Check it at certico.example/register."',
        'legal': '"{Prod} meet the energy-performance requirement of the Flemish building code, as the law requires. This is a legal minimum, not an extra sustainability benefit."',
        'absolute': '"At least 90% of the construction waste from our building sites (by weight) is recycled or reused in Belgium, based on weigh-bridge tickets. This does not apply to contaminated soil. Details: {dom}/waste."',
        'comparative': '"The Bouwhof Park apartments use 40% less energy per m² than apartments built to the legal minimum in 2020, based on the energy-performance calculation checked by an accredited assessor (May 2026). Full data: {dom}/study."',
        'future': '"We aim to cut the emissions of the materials we build with by 40% by 2030, compared with 2022. The main steps are: low-carbon cement in all our concrete by 2027 and electric site machinery by 2029. The plan is published at {dom}/plan, and an independent third-party expert checks our progress every year and publishes the findings."',
        'water': '"In 2025 our building sites used 4 m³ of water per 100 m² built, 22% less than in 2022, measured from site meters. We collect and re-use rainwater on 80% of our sites. Details: {dom}/water."',
        'packaging': '"85% of the packaging that arrives on our building sites is returned to the supplier for re-use, counted from delivery notes. Details: {dom}/packaging."',
        'transport': '"In 2025, 40% of the kilometres driven by our site vehicles were electric, measured from vehicle logs. Materials are delivered in consolidated loads, which cut delivery trips by 18%. Details: {dom}/transport."',
        'biodiversity': '"On our Bouwhof Park site we kept 80% of the existing trees and created 1.2 hectares of native green space, with yearly counts of plants and birds checked by an independent ecology institute. Details: {dom}/nature."',
        'sourcing': '"In 2025, 90% of the timber we used came from forests certified under a recognised scheme and traced back to the forest, checked by independent audits. Details: {dom}/timber."',
        'durability': '"The Bouwhof Park apartments are designed for a service life of at least 75 years and can be taken apart to re-use their materials. We keep a digital materials passport at {dom}/passport."',
        'buildings': '"The Bouwhof Park apartments have energy label A, issued by an accredited assessor in 2025. Their calculated energy use is 45 kWh per m² per year, 50% below the Flemish legal minimum. Details: {dom}/energy-label."',
        'recycl': '"30% of the aggregate in our concrete is recycled material from demolition waste, checked against the Belgian standard for recycled aggregate. Details: {dom}/recycling."',
        'materials': '"{Prod} contain no asbestos, PFAS or lead, confirmed by an independent laboratory test in April 2026. This applies to the Bouwhof Park apartments. Details: {dom}/materials."',
        'biodegradable': '"The protective sheets on our building sites are made of compostable material tested to EN 13432 and are collected for industrial composting. Details: {dom}/compost."',
        'finance': '"In 2025 we issued a bond of 80 million euro under the EU Green Bond Standard. 100% of the proceeds finance buildings with energy label A, and we publish a yearly report on how the money was used. Details: {dom}/bond."',
        'safety': '"On our building sites we recorded 12 accidents per 1,000,000 hours worked in 2025, measured with the ISO 45001 safety system and checked by an external auditor. This includes subcontractors."',
        'forced': '"To prevent forced labour on our building sites, we check that every subcontractor and its workers are registered and paid according to Belgian rules, assess the risks with the OECD due-diligence method and have a written process to put things right if a problem is found. Last reviewed on 15 May 2026. Full policy: {dom}/forced-labour."',
        'childlabour': '"To prevent child labour in our material supply chain, we verify workers\' ages at the riskiest quarries and factories, carry out 12 audits a year, and have a written process to remove any child from work and support them. Last reviewed: 15 May 2026. Details: {dom}/child-labour."',
    },
    'transport': {
        'label': '"{co} holds Green Choice certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers the Roadline Express service. Check it at certico.example/register."',
        'legal': '"Our trucks meet the Euro VI emission standard, as the law requires. This is a legal minimum, not an extra sustainability benefit."',
        'comparative': '"The Roadline Express service causes 18% less CO2 per parcel than our 2022 service, based on an independent study by GreenLab (May 2026). The comparison covers the whole delivery, from depot to door. Full data: {dom}/study."',
        'energy': '"In 2025, 100% of the electricity used at our depots came from wind power bought through guarantees of origin. Our total energy use there was 4.2 GWh, 9% lower than in 2022. Details: {dom}/energy."',
        'water': '"In 2025 our depots used 3 litres of water per vehicle washed, 25% less than in 2022, because we re-use wash water. Details: {dom}/water."',
        'waste': '"In 2025, 78% of the waste from our depots was recycled and 2% went to landfill, out of 320 tonnes in total, counted from waste-collector receipts. Target: 90% recycled by 2028. Details: {dom}/waste."',
        'packaging': '"85% of our parcel packaging is made from recycled cardboard, confirmed by the recycled-content certificate of our packaging supplier. This does not cover tape and labels. Details: {dom}/packaging."',
        'biodiversity': '"The roofs of our new depot in Antwerp carry 2 hectares of native plants, with yearly counts of plants and insects checked by an independent ecology institute. Details: {dom}/nature."',
        'sourcing': '"In 2025, 100% of the diesel replacement fuel we bought was made from waste cooking oil, certified under a recognised scheme and traced to its origin, checked by independent audits. Details: {dom}/fuel."',
        'durability': '"Our delivery vans are designed to run for at least 12 years and we refurbish their engines and batteries instead of replacing them. In 2025 we kept 140 vans on the road that would otherwise have been scrapped. Details: {dom}/fleet."',
        'buildings': '"Our newest depot has the BREEAM rating Excellent, assessed by an independent assessor in 2025. Its measured energy use is 55 kWh per m² per year. Details: {dom}/depot."',
        'finance': '"In 2025 we issued a bond of 60 million euro under the EU Green Bond Standard. 100% of the proceeds finance electric vans and charging points, and we publish a yearly report on how the money was used. Details: {dom}/bond."',
        'materials': '"The tyres we buy contain no restricted oils or heavy metals above legal limits, confirmed by the tyre supplier\'s laboratory test report in April 2026. Details: {dom}/tyres."',
        'biodegradable': '"Our void-fill and parcel tape are made from paper, without plastic, and can be recycled with household paper. Details: {dom}/packaging."',
        'future': '"We aim to cut our greenhouse-gas emissions by 50% by 2030, compared with 2019. The main steps are: renewable electricity for our depots and offices by 2027 and a switch to electric vehicles for {fleet} by 2029. The plan is published at {dom}/plan, and an independent third-party expert checks our progress every year and publishes the findings."',
        'recycl': '"40% of the plastic in our parcel bags is recycled material from household waste, checked against the Global Recycled Standard. The bags can be recycled through household collection in Belgium and the Netherlands."',
        'forced': '"To prevent forced labour among our subcontracted carriers, we check that every carrier and its drivers are registered and paid according to the rules of the country where they work, assess the risks with the OECD due-diligence method and have a written process to put things right if a problem is found. Last reviewed on 15 May 2026. Full policy: {dom}/forced-labour."',
        'childlabour': '"To prevent child labour in our purchases of vehicles, tyres and parts, we verify workers\' ages at the riskiest suppliers, carry out 12 audits a year, and have a written process to remove any child from work and support them. Last reviewed: 15 May 2026. Details: {dom}/child-labour."',
        'safety': '"Among our drivers and depot staff we recorded 5.1 accidents per 1,000,000 hours worked in 2025, measured with the ISO 45001 safety system and checked by an external auditor. This does not include temporary contractors."',
        'supply': '"86% of our subcontracted carriers, together driving 92% of our kilometres, were audited against our carrier code in 2025. 41 of the 47 problems found were fixed by year-end. Full data: {dom}/carriers."',
    },
    'retail': {
        'label': '"{co} holds Green Choice certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers our own-brand coffee. Check it at certico.example/register."',
        'legal': '"Our own-brand food meets the food-safety and labelling rules of EU law, as the law requires. This is a legal minimum, not an extra sustainability benefit."',
        'comparative': '"Our own-brand oat drink causes 60% less CO2 per litre than our own-brand cow\'s milk, based on a published life-cycle study by GreenLab (May 2026). The comparison covers farming, production and transport to our stores. Full data: {dom}/study."',
        'energy': '"In 2025, 100% of the electricity used in our stores came from wind power bought through guarantees of origin. Our total energy use was 210 GWh, 9% lower than in 2022. Details: {dom}/energy."',
        'water': '"In 2025 our stores used 0.4 m³ of water per square metre of sales area, 15% less than in 2022, measured from store meters. Details: {dom}/water."',
        'waste': '"In 2025, 94% of the unsold food in our stores was donated, turned into animal feed or composted instead of thrown away, out of 12,000 tonnes in total, counted by weight at store level. Target: 97% by 2028. Details: {dom}/waste."',
        'packaging': '"85% of the plastic packaging of our own-brand products is recycled or recyclable in Belgium, confirmed by an independent recyclability assessment. This does not cover labels and closures. Details: {dom}/packaging."',
        'transport': '"In 2025, 35% of the kilometres driven by our delivery trucks were electric or on biogas, measured from vehicle logs. Emissions from our transport were 19,000 tonnes CO2e, 12% lower than in 2022. Details: {dom}/transport."',
        'biodiversity': '"In 2025 we asked our fruit and vegetable growers to protect pollinators. 40% of our fresh produce now comes from farms that plant flower strips and are checked every year by an independent auditor. Details: {dom}/nature."',
        'sourcing': '"In 2025, 100% of our own-brand coffee was certified under the Responsible Sourcing Standard and traced back to the cooperative, checked by independent audits. Details: {dom}/coffee."',
        'durability': '"Our own-brand kitchen appliances are designed to last at least 8 years, come with a 5-year guarantee, and we sell spare parts for 10 years. Details: {dom}/appliances."',
        'buildings': '"Our newest store has the BREEAM rating Excellent, assessed by an independent assessor in 2025. Its measured energy use is 160 kWh per m² per year, 30% below our 2020 stores. Details: {dom}/store."',
        'finance': '"In 2025 we issued a bond of 120 million euro under the EU Green Bond Standard. 100% of the proceeds finance energy savings and solar panels in our stores, and we publish a yearly report on how the money was used. Details: {dom}/bond."',
        'materials': '"Our own-brand cleaning products contain no phosphates or microplastics, confirmed by an independent laboratory test in April 2026. This applies to the {co} cleaning range. Details: {dom}/cleaning."',
        'biodegradable': '"Our own-brand fruit and vegetable bags are made of compostable material tested to EN 13432 and can go in the food-waste bin. They are not suitable for home composting. Details: {dom}/bags."',
        'recycl': '"40% of the plastic in our own-brand bottles is recycled material from household waste, checked against the Global Recycled Standard. The bottles can be recycled through household collection in Belgium and the Netherlands."',
        'safety': '"In our stores we recorded 8.6 accidents per 1,000,000 hours worked in 2025, measured with the ISO 45001 safety system and checked by an external auditor. This does not include temporary staff."',
        'supply': '"86% of our own-brand suppliers, together supplying 92% of our own-brand products, were audited against the amfori BSCI standard in 2025. 41 of the 47 problems found were fixed by year-end. Full data: {dom}/suppliers."',
        'wage': '"In 2025, 100% of our own store employees earned at least the sector minimum and 88% earned at least a living wage, defined by the Anker method for their region. For the others we are raising pay by 1 January 2027. Details: {dom}/wages."',
    },
    'food': {
        'label': '"{co} holds Green Choice certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers the oat drinks made at our Ghent plant. Check it at certico.example/register."',
        'legal': '"{Prod} meet the food-safety and labelling rules of EU law, as the law requires. This is a legal minimum, not an extra sustainability benefit."',
        'comparative': '"The Linde Oat Drink causes 60% less CO2 per litre than cow\'s milk, based on a published life-cycle study by GreenLab (May 2026). The comparison covers farming, production and transport to the shop. Full data: {dom}/study."',
        'materials': '"{Prod} contain only the ingredients listed on the pack and no artificial colours or preservatives, confirmed by our recipe records and an independent laboratory test in April 2026. This applies to the oat drink range. Details: {dom}/ingredients."',
        'sourcing': '"In 2025, 92% of our oats came from farms certified under the Responsible Sourcing Standard and traced back to the farm, checked by independent audits. The other 8% is covered by a supplier improvement plan. Details: {dom}/oats."',
        'durability': '"Our returnable glass bottles are re-used on average 20 times before they are recycled, counted from our deposit-system records in 2025. Details: {dom}/bottles."',
        'buildings': '"Our Ghent plant has the BREEAM rating Excellent, assessed by an independent assessor in 2025. Its measured energy use is 210 kWh per m² per year. Details: {dom}/plant."',
        'finance': '"In 2025 we issued a bond of 70 million euro under the EU Green Bond Standard. 100% of the proceeds finance energy savings and renewable heat at our Ghent plant, and we publish a yearly report on how the money was used. Details: {dom}/bond."',
        'biodegradable': '"Our compostable trays for ready meals break down fully within 12 weeks in industrial composting, tested to EN 13432. They are not suitable for home composting; dispose of them in the food-waste bin. Details: {dom}/trays."',
        'safety': '"At our Ghent plant we recorded 6.4 accidents per 1,000,000 hours worked in 2025, measured with the ISO 45001 safety system and checked by an external auditor. This does not include temporary contractors."',
        'forced': '"To prevent forced labour in our cocoa supply chain, we trace the cocoa back to the cooperative, assess the risks with the OECD due-diligence method and have a written process to put things right if a problem is found. Last reviewed on 15 May 2026. Full policy: {dom}/forced-labour."',
    },
    'agri': {
        'label': '"{co} holds Green Choice certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers the milk produced on our farms. Check it at certico.example/register."',
        'legal': '"Our farms meet the manure and nitrogen rules of Flemish law, as the law requires. This is a legal minimum, not an extra sustainability benefit."',
        'comparative': '"The milk from our farms causes 15% less CO2 per litre than the average Belgian milk, based on a life-cycle calculation by GreenLab (May 2026). The comparison covers the farm, not transport or processing. Full data: {dom}/study."',
        'energy': '"In 2025, 100% of the electricity used on our farms came from our own solar panels and wind power bought through guarantees of origin. Our total energy use was 1.9 GWh, 9% lower than in 2022. Details: {dom}/energy."',
        'water': '"In 2025 our farms used 4.2 litres of water per litre of milk produced, 18% less than in 2022, because we re-use cooling water for the animals. Details: {dom}/water."',
        'waste': '"In 2025, 88% of the waste from our farms was recycled or returned to the fields as fertiliser, out of 760 tonnes in total, counted by weight. Target: 95% by 2028. Details: {dom}/waste."',
        'biodiversity': '"On our farms we planted 40 km of hedgerows and 12 hectares of flower strips between 2021 and 2025. Yearly counts of bird and insect species, checked by an independent ecology institute, show a 35% rise in species. Details: {dom}/nature."',
        'sourcing': '"In 2025, 100% of the soy in our animal feed was certified deforestation-free under a recognised scheme and traced back to the farm, checked by independent audits. Details: {dom}/feed."',
        'materials': '"Our dairy products contain no added hormones and no antibiotic residues above legal limits, confirmed by the dairy\'s test results in 2025. This applies to milk from our own farms. Details: {dom}/quality."',
        'biodegradable': '"Our feed bags are made of paper and can be recycled with household paper. Details: {dom}/bags."',
        'durability': '"Our barns are built to last at least 50 years, and we re-use the roof structure and floors when we renovate. Details: {dom}/barns."',
        'buildings': '"Our newest barn has solar panels covering 100% of its electricity use, measured over the whole of 2025, and a ventilation system with a measured energy use of 35 kWh per cow per year. Details: {dom}/barns."',
        'finance': '"In 2025 we issued a bond of 15 million euro under the EU Green Bond Standard. 100% of the proceeds finance solar panels and manure-processing systems on our farms, and we publish a yearly report on how the money was used. Details: {dom}/bond."',
        'safety': '"On our farms we recorded 9.8 accidents per 1,000,000 hours worked in 2025, measured with a farm safety register and checked by an external auditor. This does not include seasonal workers from agencies."',
        'forced': '"To prevent forced labour among the seasonal workers on our farms, we check that every worker is registered, housed to a set standard and paid according to Belgian rules, assess the risks with the OECD due-diligence method and have a written process to put things right if a problem is found. Last reviewed on 15 May 2026. Full policy: {dom}/forced-labour."',
    },
    'textile': {
        'label': '"{co} holds Green Choice certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers the jeans made at our Porto factory. Check it at certico.example/register."',
        'legal': '"{Prod} contain none of the substances that EU law restricts, as the law requires (EU REACH). This is a legal minimum, not an extra sustainability benefit."',
        'comparative': '"The Lindhout 501 jeans use 45% less water to make than our 2022 jeans, based on an independent life-cycle study by GreenLab (May 2026). The comparison covers fabric and finishing, not washing at home. Full data: {dom}/study."',
        'water': '"In 2025 our finishing plant used 38 litres of water per pair of jeans, 35% less than in 2022, measured from plant meters. Details: {dom}/water."',
        'waste': '"In 2025, 72% of our fabric offcuts were recycled into new yarn or reused, out of 540 tonnes in total, counted by weight. Target: 85% by 2028. Details: {dom}/waste."',
        'packaging': '"100% of our garment bags are made from recycled plastic and can be recycled through household collection in Belgium and the Netherlands, confirmed by the supplier\'s certificate. Details: {dom}/packaging."',
        'materials': '"{Prod} contain no PFAS or azo dyes, confirmed by an independent laboratory test in April 2026. This applies to the Lindhout jeans range. Details: {dom}/materials."',
        'sourcing': '"In 2025, 78% of our cotton came from farms certified under the Responsible Sourcing Standard and traced back to the farm, checked by independent audits. The other 22% is covered by a supplier improvement plan. Details: {dom}/cotton."',
        'durability': '"The Lindhout 501 jeans are designed to last at least 100 washes, tested in the {co} wear test. We repair them for free for 5 years at {dom}/repair."',
        'recycl': '"40% of the cotton in the Lindhout 501 jeans is recycled cotton from old garments, checked against the Global Recycled Standard. The jeans can be returned to our stores for recycling."',
        'biodegradable': '"Our organic cotton T-shirts are made without elastane or polyester and break down fully under industrial composting, tested to EN 13432 (fabric only, not labels and threads). Details: {dom}/compost."',
        'finance': '"In 2025 we issued a bond of 30 million euro under the EU Green Bond Standard. 100% of the proceeds finance energy savings and solar panels at our Porto factory, and we publish a yearly report on how the money was used. Details: {dom}/bond."',
        'buildings': '"Our Porto factory has the BREEAM rating Very Good, assessed by an independent assessor in 2025. Its measured energy use is 140 kWh per m² per year. Details: {dom}/factory."',
        'forced': '"To prevent forced labour in our cotton supply chain, we trace the cotton back to the farm, assess the risks with the OECD due-diligence method and have a written process to put things right if a problem is found. Last reviewed on 15 May 2026. Full policy: {dom}/forced-labour."',
        'supply': '"86% of our garment factories, together making 92% of our jeans, were audited against the amfori BSCI standard in 2025. 41 of the 47 problems found were fixed by year-end. Full data: {dom}/factories."',
        'wage': '"In 2025, 94% of the workers in our own Porto factory earned at least a living wage, defined by the Anker method for their region. For the other 6% we are raising pay by 1 January 2027. Details: {dom}/wages."',
    },
    'manufacturing': {
        'label': '"{co} holds Green Choice certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers the products made at our Genk plant. Check it at certico.example/register."',
        'comparative': '"The Ferrum X200 component causes 18% less CO2 per tonne than the 2022 version, based on an independent life-cycle study by GreenLab (May 2026). The comparison covers production and transport, not use. Full data: {dom}/study."',
        'buildings': '"Our Genk plant has the BREEAM rating Very Good, assessed by an independent assessor in 2025. Its measured energy use is 190 kWh per m² per year. Details: {dom}/plant."',
        'finance': '"In 2025 we issued a bond of 50 million euro under the EU Green Bond Standard. 100% of the proceeds finance energy savings and electric furnaces at our Genk plant, and we publish a yearly report on how the money was used. Details: {dom}/bond."',
        'sourcing': '"In 2025, 70% of the metal ore we bought came from mines certified under a recognised responsible-mining standard and traced back to the mine, checked by independent audits. Details: {dom}/ore."',
        'durability': '"The Ferrum X200 component is designed to last at least 20 years and is tested in the {co} lifetime test. We guarantee spare parts for 15 years and offer repairs at {dom}/repair."',
        'forced': '"To prevent forced labour in our metal supply chain, we trace the ore back to the mine, assess the risks with the OECD due-diligence method and have a written process to put things right if a problem is found. Last reviewed on 15 May 2026. Full policy: {dom}/forced-labour."',
        'supply': '"86% of our first-tier suppliers, together supplying 92% of our purchases, were audited against the Responsible Minerals Assurance Process in 2025. 41 of the 47 problems found were fixed by year-end. Full data: {dom}/suppliers."',
    },
    'waste': {
        'label': '"{co} holds Green Choice certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers our recycled plastic granulate. Check it at certico.example/register."',
        'legal': '"Our sorting plants hold and follow the environmental permit required by Flemish law. This is a legal minimum, not an extra sustainability benefit."',
        'recycl': '"78% of the plastic waste we collected in 2025 was turned into recycled granulate that replaces new plastic, and 22% was burned for energy, measured by weight at our own sorting plants. Details: {dom}/results."',
        'absolute': '"At least 90% of the glass we collect (by weight) is recycled into new glass bottles in Belgium, based on our plant\'s mass-balance records in 2025. This does not apply to heat-resistant glass. Details: {dom}/glass."',
        'comparative': '"Our recycled plastic granulate causes 65% less CO2 per tonne than new plastic, based on an independent life-cycle study by GreenLab (May 2026). The comparison covers production only. Full data: {dom}/study."',
        'waste': '"In 2025, 78% of the plastic waste we collected was recycled and 22% was burned for energy, out of 42,000 tonnes in total, counted by weight at our sorting plants. Target: 85% recycled by 2028. Details: {dom}/waste."',
        'forced': '"To prevent forced labour among the companies and municipalities that deliver waste to us, and among our own subcontracted sorters, we check that every worker is registered and paid according to Belgian rules, assess the risks with the OECD due-diligence method and have a written process to put things right if a problem is found. Last reviewed on 15 May 2026. Full policy: {dom}/forced-labour."',
        'childlabour': '"To prevent child labour in the export of the waste streams we sell, we only sell to buyers whose plants we have visited or had audited, check the age of the workers there, and have a written process to stop sales if a child is found at work. Last reviewed: 15 May 2026. Details: {dom}/child-labour."',
        'sourcing': '"In 2025, 100% of the waste we collected came from customers who signed our waste-acceptance rules, and 98% of incoming loads passed our entry checks, counted at the weigh-bridge. Details: {dom}/intake."',
        'supplier': '"We work with the companies and municipalities that deliver waste to us to improve sorting at the source, through dialogue and pilot projects. In 2025, 30% of the waste we collected came from partners taking part, up from 18% in 2023. Target: 70% by 2030. Progress: {dom}/partners."',
        'durability': '"Our recycled plastic granulate is used in products that are designed to last at least 20 years, such as drainage pipes, and it can be recycled again at the end of their life. Details: {dom}/granulate."',
        'biodegradable': '"Our compost from garden and food waste is sold in paper bags and meets the quality standard for compost in Flanders, checked by independent sampling every quarter. Details: {dom}/compost."',
        'materials': '"Our recycled plastic granulate contains no lead or cadmium above legal limits, confirmed by an independent laboratory test in April 2026. This applies to granulate sold under the {co} brand. Details: {dom}/granulate."',
        'finance': '"In 2025 we issued a bond of 40 million euro under the EU Green Bond Standard. 100% of the proceeds finance new sorting lines that raise the share of waste recycled, and we publish a yearly report on how the money was used. Details: {dom}/bond."',
        'buildings': '"Our newest sorting plant has the BREEAM rating Excellent, assessed by an independent assessor in 2025. Its measured energy use is 120 kWh per m² per year. Details: {dom}/plant."',
    },
}

# Sector label -> profile. Matched on lower-case keywords in the scanned company's sector label (the keyword list
# is checked in order, so more specific entries come first).
_SECTOR_KEYWORDS = [
    ('finance', ('banking', 'bank', 'insurance', 'financial', 'asset management', 'investment')),
    ('energy', ('energy and utilities', 'energy', 'utilities', 'utility', 'power')),
    ('waste', ('waste management', 'environmental services', 'recycling')),
    ('construction', ('construction', 'infrastructure', 'real estate', 'property')),
    ('transport', ('transport', 'logistics', 'shipping', 'aviation', 'delivery')),
    ('textile', ('fashion', 'textile', 'apparel', 'clothing', 'garment')),
    ('retail', ('food retail', 'supermarket', 'discount', 'retail', 'grocery')),
    ('hospitality', ('accommodation', 'hospitality', 'hotel', 'food service', 'catering', 'restaurant', 'leisure', 'tourism', 'arts, entertainment')),
    ('agri', ('agriculture', 'farming', 'agricultural', 'livestock', 'dairy farming')),
    ('manufacturing', ('pharmaceutical',)),
    ('food', ('food and beverage', 'food manufacturing', 'beverage', 'brewery', 'ingredients', 'flavors', 'nutrition')),
    ('digital', ('digital', 'technology', 'software', 'telecom', 'it services')),
    ('manufacturing', ('manufacturing', 'chemicals', 'chemical', 'metals', 'materials', 'pharmaceutical', 'agrochemical', 'automotive', 'mining', 'industrial')),
    ('services', ('professional', 'business services', 'staffing', 'human resources', 'education', 'health', 'veterinary', 'media', 'facilities', 'consult')),
]


def profile_for_sector(sector_label):
    low = str(sector_label or '').lower()
    for profile, words in _SECTOR_KEYWORDS:
        if any(w in low for w in words):
            return profile
    return 'general'


def _pack(lang):
    """(PROFILES, EXAMPLES, OVERRIDES) of a language; English unless the language module is available."""
    mod = LANGUAGES.get(lang)
    if mod is None:
        return PROFILES, EXAMPLES, OVERRIDES
    return mod.PROFILES, mod.EXAMPLES, mod.OVERRIDES


def example(key, sector_label='', subject='', lang='en'):
    """The fictional example for `key` (see EXAMPLES), adapted to the sector profile of `sector_label`. A broad claim
    (key generic / default) about a PRODUCT, range or collection (`subject` == 'product') gets a product-level fact
    instead of a company-level one. `lang` is the language of the claim ('en', 'nl' or 'fr'): the example is written
    in that language."""
    profile = profile_for_sector(sector_label)
    if subject == 'product' and key in ('generic', 'default'):
        key = 'product'
    profiles, examples, overrides = _pack(lang)
    text = overrides.get(profile, {}).get(key) or examples.get(key)
    if not text:
        return ''
    tokens = dict(profiles['general'])
    tokens.update(profiles.get(profile, {}))
    tokens['Thing'] = tokens['thing'][:1].upper() + tokens['thing'][1:]
    # a few examples need a generic fact per sector
    return text.format(**tokens)


# Product-level generic fact per sector: shown when the claim is about a product, range or collection (not the company or a site).
_PRODUCT_GENERIC = {
    'general': '"The Nordwind Aqua bottle is made from 60% recycled plastic (by weight), verified by the supplier\'s Global Recycled Standard certificate valid until March 2027. This applies to the 0.5-litre bottle only, not to the cap and label. Details: nordwind.example/aqua."',
    'food': '"The Linde Oat Drink carton is made of 82% paper from certified forests (by weight) and can be recycled with household paper in Belgium and the Netherlands, tested by an independent laboratory in April 2026. This applies to the 1-litre carton only, not to the cap. Details: linde.example/carton."',
    'agri': '"The Groenhof farm milk comes from cows that graze outdoors for at least 180 days a year, confirmed by the yearly inspection of an independent certifier in 2025. This applies to the milk sold under the Groenhof label only. Details: groenhof.example/grazing."',
    'textile': '"The Lindhout 501 jeans contain 40% recycled cotton (by weight), verified by the Global Recycled Standard certificate of our fabric mill, valid until March 2027. This applies to this model only, not to the rest of the range. Details: lindhout.example/501."',
    'retail': '"Our own-brand coffee carries Responsible Sourcing Standard certificate number 12345, issued by Certico Audit and valid until 31 March 2027. It covers the 500 g own-brand coffee only. Check it at certico.example/register."',
    'hospitality': '"The Zonneduin Seaside hotel has the BREEAM rating Very Good, assessed by an independent assessor in 2025, and bought 100% of its electricity in 2025 as wind power with guarantees of origin. This applies to this hotel only. Details: zonneduin.example/hotel."',
    'finance': '"The Noorder Renewables Fund is classified as an SFDR Article 8 fund and had 62% of its assets invested in renewable-energy and energy-saving projects at the end of 2025. This applies to this fund only. The selection rules and the full holdings are published at noorderbank.example/renewables-fund."',
    'energy': '"The Brightgrid Wind tariff was matched hour by hour with wind power generated in Belgium in 2025, checked by an independent auditor. This applies to this tariff only, not to our other tariffs. Details: brightgrid.example/wind-tariff."',
    'construction': '"The Bouwhof Park apartments have energy label A, issued by an accredited assessor in 2025. Their calculated energy use is 45 kWh per m² per year. This applies to this development only. Details: bouwhof.example/energy-label."',
    'transport': '"The Roadline Express service delivered 40% of its city-centre parcels with electric vans in 2025, measured from vehicle logs. This applies to the Express service in Belgium only. Details: roadline.example/express."',
    'manufacturing': '"The Ferrum X200 component is made with 45% recycled steel (by weight), confirmed by the steel supplier\'s certificate in 2025. This applies to the X200 only, not to other Ferrum products. Details: ferrum.example/x200."',
    'digital': '"The Cloudhaven Storage service ran on 100% wind and solar electricity in 2025, bought through guarantees of origin. This applies to this service in our Belgian data centres only. Details: cloudhaven.example/storage."',
    'services': '"The Alder advisory service holds 70% of its client meetings online, which cut our business-travel emissions per employee by 23% between 2022 and 2025, measured from travel bookings. This applies to the advisory service only. Details: alder.example/travel."',
    'waste': '"The Renova recycled plastic granulate is made from 100% post-consumer plastic waste (by weight), confirmed by our plant\'s mass-balance records in 2025. This applies to this granulate only. Details: renova.example/granulate."',
}
for _name, _text in _PRODUCT_GENERIC.items():
    PROFILES[_name]["product_generic"] = _text.strip('"')


# ---------------------------------------------------------------------------------------------------------------
# A short note under every ready-to-use rewrite: WHY the wording follows the rules (EmpCo = Directive (EU) 2024/825,
# which amended the Unfair Commercial Practices Directive, UCPD) and WHEN it may be used. Plain language; the numbers
# of Annex I are those of the UCPD blacklist as amended by EmpCo (2a label, 4a generic claim, 4b whole-product or
# whole-business claim, 4c offsetting claim, 10a legal requirement presented as a feature).
# ---------------------------------------------------------------------------------------------------------------
_MEASURED = "Use it only with the underlying records (%s) on file."
NOTES = {
    'generic': "Generic wording{such} is banned by EmpCo (Annex I point 4a) unless recognised excellent environmental performance can be shown. Replace it by one specific fact, placed in the same sentence or the same medium, not only behind a link. Use only a fact you can prove, and keep the evidence on file.",
    'default': "Replace the wording by a specific statement that can be checked, in the same sentence or medium (EmpCo Annex I points 4a and 4b; UCPD Article 6). Say what it covers and for which period, and keep the evidence on file.",
    'product': "A claim about a product, range or collection must say which product it is true for (EmpCo Annex I point 4b bans presenting one aspect as if the whole product were green). Use only a fact that you can prove for exactly those products.",
    'neutral': "EmpCo Annex I point 4c bans claiming, on the basis of offsetting, that a product is climate neutral or has a reduced or positive climate impact. A company-wide neutrality claim needs a separate assessment of its boundary, emissions and real reductions (4a, 4b). This wording drops 'neutral' and claims only real reductions; funding is shown separately. Keep the calculation on file.",
    'emissions': "A measured reduction with its period, coverage and method is not an unspecific claim (EmpCo Annex I points 4a and 4b). Use it only if the percentage can be reproduced from your own emission calculation, and keep that calculation on file.",
    'label': "Annex I point 2a bans a sustainability label that is not based on a certification scheme or set by a public authority. Use this only for a scheme with an independent certifier; the certificate number and the public register make it checkable. Do not show it for products or sites the certificate does not cover.",
    'visual': "An icon or badge that works as a sustainability label falls under Annex I point 2a: it must be backed by a certification scheme or a public authority, and the sentence must name who awards it and what it covers. A self-made leaf or globe icon used that way is not allowed; a purely decorative image is not a label, but check what it suggests.",
    'recycl': "A recycled-content claim must say how much, of what, checked against which standard, and where the product can really be recycled (EmpCo Annex I points 4a and 4b; UCPD Article 6). Use it only if you hold the supplier's proof of recycled content.",
    'legal': "Annex I point 10a bans presenting a legal requirement as a distinctive feature of your offer. Either remove the claim, or state it neutrally as a compliance fact, as here, and never as a benefit.",
    'absolute': "Absolute wording (100%, zero, fully) must be literally true for everything it refers to, or the exceptions must stand next to it (Annex I point 4b; UCPD Article 6). Use it only if the share is measured and the exceptions are listed.",
    'comparative': "A comparison must be between products with the same purpose, say what is compared and how, and be kept up to date (UCPD Articles 6 and 7). Use it only if the study or data are public and still current, and name the product you compare with.",
    'future': "A future environmental claim needs a detailed, realistic plan with measurable, time-bound targets, verified regularly by an independent third-party expert whose findings are public (UCPD Article 6(2)(d), added by EmpCo). Do not publish the goal until the plan and the expert exist. A link only helps if the published plan really meets these requirements.",
    'future_climate': "A net-zero or emission target is a future environmental claim: UCPD Article 6(2)(d), added by EmpCo, requires a detailed, realistic plan with measurable, time-bound targets, verified regularly by an independent third-party expert whose findings are public. Say whether offsets count. Do not publish the target until the plan and the expert exist. A link only helps if the published plan really meets these requirements.",
    'supplier': "Say what you actually do with suppliers and how much of your purchasing it reaches, with a target; do not suggest that the whole supply chain is sustainable (EmpCo Annex I point 4b). Use only figures you can reproduce from your purchasing data.",
    'energy': "'Green' or 'renewable' energy is a generic claim unless it says how much, from which source, for which sites and which year (EmpCo Annex I point 4a). " + _MEASURED % "meter data and certificates of origin",
    'water': "'Water-saving' is a generic claim unless it gives the amount, the unit, the comparison year and the sites (EmpCo Annex I point 4a). " + _MEASURED % "meter readings",
    'waste': "'Zero waste' or 'waste-free' is an absolute claim unless it is literally true. Give the share, the weight, the year and what is counted (EmpCo Annex I points 4a and 4b). " + _MEASURED % "waste-collector receipts",
    'packaging': "'Eco-friendly packaging' is a generic claim; name the packaging, the property and the part it does not cover (EmpCo Annex I points 4a and 4b). " + _MEASURED % "the packaging supplier's certificates or test reports",
    'transport': "'Green' or 'clean' transport is a generic claim unless it gives the share, the unit and the year (EmpCo Annex I point 4a). " + _MEASURED % "vehicle logs and fuel or charging data",
    'biodiversity': "'Nature-positive' or 'biodiversity-friendly' is a generic claim unless it names the site, the action and how the effect is measured (EmpCo Annex I points 4a and 4b). " + _MEASURED % "survey reports of the independent party",
    'biodegradable': "Biodegradable or compostable claims need the conditions (industrial or home composting), the time and the test standard, otherwise they are generic or misleading (Annex I points 4a and 4b). Do not say 'home compostable' unless that is certified. Keep the test report on file.",
    'materials': "'Natural', 'chemical-free' or 'pure' are absolute or generic claims. Name what is absent or present, the test and the products it covers (EmpCo Annex I points 4a and 4b). " + _MEASURED % "the laboratory report",
    'sourcing': "'Responsibly sourced' is a generic claim unless it names the raw material, the scheme, the share and how traceability is checked (EmpCo Annex I points 4a and 4b). " + _MEASURED % "audit reports and certificates",
    'durability': "A durability claim needs a tested lifetime and a real repair or spare-parts commitment, stated in the same medium (EmpCo Annex I point 4a; UCPD Article 6). " + _MEASURED % "the lifetime test and the spare-parts commitment",
    'buildings': "'Sustainable building' is a generic claim; name the rating, the assessor, the year and the measured use (EmpCo Annex I points 4a and 4b). " + _MEASURED % "the assessor's certificate",
    'finance': "Do not call a fund, bond or loan 'green' or 'sustainable' without saying what it finances and under which rules (EmpCo Annex I point 4a; the EU rules on fund disclosure apply as well). Use it only with the published selection rules and holdings.",
    # social claims: not an EmpCo environmental claim, general UCPD rules apply
    'default_social': "No EmpCo blacklist item targets social claims as such (a social badge or label can still fall under point 2a); they are judged case by case under the general UCPD rules on misleading claims (Articles 6 and 7). State who is covered, how it is measured and when, and say what is not covered. Use only figures you can reproduce from your own records.",
    'human': "No EmpCo blacklist item targets social claims as such (a social badge or label can still fall under point 2a); they are judged case by case under the general UCPD rules on misleading claims (Articles 6 and 7). Describe what you actually do (risk assessment, reporting line, remedy) and when it was last reviewed; do not promise that no harm occurs.",
    'forced': "No EmpCo blacklist item targets social claims as such (a social badge or label can still fall under point 2a); they are judged case by case under the general UCPD rules on misleading claims (Articles 6 and 7). Do not guarantee 'no forced labour' in your supply chain; describe the checks you really carry out. The EU Forced Labour Regulation (2024/3015) applies from 14 December 2027.",
    'childlabour': "No EmpCo blacklist item targets social claims as such (a social badge or label can still fall under point 2a); they are judged case by case under the general UCPD rules on misleading claims (Articles 6 and 7). Do not guarantee 'no child labour'; describe the checks, the number of audits and the process when a child is found. Use only what your audit records show.",
    'supply': "No EmpCo blacklist item targets social claims as such (a social badge or label can still fall under point 2a); they are judged case by case under the general UCPD rules on misleading claims (Articles 6 and 7). Say how many suppliers (or what share of purchases) were audited, against which standard, and how many findings were fixed. Use only figures from your audit records.",
    'safety': "No EmpCo blacklist item targets social claims as such (a social badge or label can still fall under point 2a); they are judged case by case under the general UCPD rules on misleading claims (Articles 6 and 7). Give the accident rate, the period, who is included and who is not. Use only figures from your safety register.",
    'diversity': "No EmpCo blacklist item targets social claims as such (a social badge or label can still fall under point 2a); they are judged case by case under the general UCPD rules on misleading claims (Articles 6 and 7). Give the share, the date and exactly which group of people it counts. Use only figures from your HR records.",
    'aspirational': "No EmpCo blacklist item targets social claims as such (a social badge or label can still fall under point 2a); they are judged case by case under the general UCPD rules on misleading claims (Articles 6 and 7). A goal is only credible next to what has been achieved so far and a date; report progress every year.",
    'community': "No EmpCo blacklist item targets social claims as such (a social badge or label can still fall under point 2a); they are judged case by case under the general UCPD rules on misleading claims (Articles 6 and 7). Say what was done, for how many people, where and in which year. Use only figures you can reproduce from your records.",
    'wage': "No EmpCo blacklist item targets social claims as such (a social badge or label can still fall under point 2a); they are judged case by case under the general UCPD rules on misleading claims (Articles 6 and 7). Name the benchmark for 'living wage', the share of people who earn it and what you do for the others. Use only payroll data.",
    'unions': "No EmpCo blacklist item targets social claims as such (a social badge or label can still fall under point 2a); they are judged case by case under the general UCPD rules on misleading claims (Articles 6 and 7). Give the share covered by a collective agreement and the date, and say who confirms it. Use only figures you can document.",
    'training': "No EmpCo blacklist item targets social claims as such (a social badge or label can still fall under point 2a); they are judged case by case under the general UCPD rules on misleading claims (Articles 6 and 7). Give the share of people trained, the average hours and the programme. Use only figures from your training records.",
}
NOTE_ALIASES = {'future_supplier': 'future', 'future_energy': 'future', 'future_waste': 'future', 'future_packaging': 'future', 'future_transport': 'future'}


def note(key, trigger='', claim_type='', lang='en'):
    """One or two plain sentences: why the rewrite follows EmpCo (or, for social claims, the general rules) and when it
    may be used. For a generic claim the wording that triggered the finding is named."""
    mod = LANGUAGES.get(lang)
    notes = mod.NOTES if mod is not None else NOTES
    such = mod.SUCH if mod is not None else ' such as %s'
    text = notes.get(NOTE_ALIASES.get(key, key)) or notes['default']
    if '{such}' in text:
        trig = ' '.join(str(trigger or '').split())
        text = text.replace('{such}', such % ('\u201c%s\u201d' % trig) if 2 < len(trig) <= 40 else '')
    return text


# ---------------------------------------------------------------------------------------------------------------
# Dutch and French versions (v97.2): a claim in Dutch or French gets its rewrite, example and note in that language.
# Same keys and tokens as above; see rewrite_examples_nl.py / rewrite_examples_fr.py.
# ---------------------------------------------------------------------------------------------------------------
import rewrite_examples_nl as _nl
import rewrite_examples_nl_sectors as _nl_sectors
import rewrite_examples_fr as _fr
import rewrite_examples_fr_sectors as _fr_sectors

_nl.OVERRIDES = _nl_sectors.OVERRIDES
_fr.OVERRIDES = _fr_sectors.OVERRIDES
LANGUAGES = {'nl': _nl, 'fr': _fr}


def template(key, lang='en'):
    """The fill-in sentence for `key` in `lang`, or '' for English / an unknown key (the caller keeps the English one)."""
    mod = LANGUAGES.get(lang)
    return mod.TEMPLATES.get(key, '') if mod is not None else ''


def generic_subject_template(category, lang='en'):
    """The template for a broad claim about a product / the company, in `lang` ('{S}' marks the subject)."""
    mod = LANGUAGES.get(lang)
    return mod.GENERIC_SUBJECT.get(category, '') if mod is not None else ''


def link_placeholder(lang='en'):
    """(placeholder, replacement prefix) for the link, e.g. ('[link]', 'link on') in English."""
    mod = LANGUAGES.get(lang)
    word = mod.LINK_WORD if mod is not None else 'link'
    on = mod.LINK_ON if mod is not None else 'link on'
    return '[' + word + ']', on


# v101.8: the wording of topics that had no wording of their own (assortment, buildings, water, food waste, charging, "first")
import rewrite_topics as _topics
_topics.install(__import__(__name__))
