"""Topic-specific rewrites (v101.8): the suggested wording has to be about the subject of the claim.

A claim about plant-based sales, new buildings, water, food waste, charging points or "the first retailer to ..." used to get the
climate or the neutral "cut our emissions" wording. This module holds, per topic and per language (English, Dutch, French):
the fill-in template, the fictional example and the note. `install()` adds them to rewrite_examples and its language modules; app.py
reads the English templates from here to build its topic tables.
"""

_TAIL_EN = ("The plan, with its steps and the budget set aside, is published at {link}, and {expert} checks our progress every {period} and publishes the findings.\"")
_TAIL_NL = ("Het plan, met de stappen en het gereserveerde budget, staat op {link} en {expert} controleert onze voortgang elke {period} en publiceert de bevindingen.\"")
_TAIL_FR = ("Le plan, avec ses étapes et le budget prévu, est publié sur {link} et {expert} vérifie nos progrès {period} et publie ses conclusions.\"")


def _tail(lang, example=False):
    if example:
        return {'en': "The plan, with its steps and the budget set aside, is published at {dom}/plan, and an independent third-party expert checks our progress every year and publishes the findings.\"",
                'nl': "Het plan, met de stappen en het gereserveerde budget, staat op {dom}/plan en een onafhankelijke externe deskundige controleert onze voortgang elk jaar en publiceert de bevindingen.\"",
                'fr': "Le plan, avec ses étapes et le budget prévu, est publié sur {dom}/plan et un expert indépendant externe vérifie nos progrès chaque année et publie ses conclusions.\""}[lang]
    return {'en': _TAIL_EN.format(link='[link]', expert='[an independent third-party expert]', period='[period]'),
            'nl': _TAIL_NL.format(link='[link]', expert='[een onafhankelijke externe deskundige]', period='[periode]'),
            'fr': _TAIL_FR.format(link='[lien]', expert='[un expert indépendant externe]', period='[tous les ans / tous les deux ans]')}[lang]


# ---------------------------------------------------------------------------------------------------------------------------
# Templates
# ---------------------------------------------------------------------------------------------------------------------------
TEMPLATES = {
    'en': {
        # the neutral future wording: no topic, so no emissions in it
        'future': '"We aim to [concrete goal, with a figure: what, how much] by [year], up from [X] in [latest year], measured by [how you count]. The plan to get there has these main steps: [steps with dates and the budget set aside]. It is published at [link], and [an independent third-party expert] checks our progress every [period] and publishes the findings."',
        'future_assortment': '"We aim to raise the share of [product group, e.g. plant-based or organic products] in [our range / our sales in which country] from [X%] in [latest year] to [X%] by [year], counted by [sales volume / revenue / number of products]. Interim target: [X%] by [year]. ' + _tail('en'),
        'future_buildings': '"We aim to build [X%] of our new [stores / buildings] to [named standard and level, e.g. BREEAM Very Good or higher] by [year], up from [X%] in [latest year], assessed by [named independent assessor]. This covers [new builds only / also renovations]. Interim target: [X%] by [year]. ' + _tail('en'),
        'future_water': '"We aim to cut our water use by [X%] by [year], compared with [base year], at [which sites, or the whole company], measured in [m³ per unit made / total m³]. Interim target: [X%] by [year]. ' + _tail('en'),
        'future_sourcing': '"We aim to source [X%] of our [raw material, e.g. cocoa / palm oil / soy / timber] from [named certification scheme or origin, e.g. deforestation-free supply chains] by [year], up from [X%] in [latest year], traced back to [the farm / plantation / forest]. Interim target: [X%] by [year]. ' + _tail('en'),
        'future_nature': '"We aim to [protect / restore / plant] [X hectares or X trees] of [type of area, e.g. forest or wetland] at [named place] by [year], measured by [method, e.g. a yearly survey by an independent ecologist]. Interim target: [X] by [year]. ' + _tail('en'),
        'future_foodwaste': '"We aim to cut our food waste by [X%] by [year], compared with [base year], measured in [kilograms per store / total tonnes] at [which sites]. Unsold food that is left will be [donated to named food banks / used as animal feed / recycled]. Interim target: [X%] by [year]. ' + _tail('en'),
        'assortment': '"In [year], [X%] of the [products / sales] in [our range / our stores in which country] were [product group, e.g. plant-based or organic], up from [X%] in [earlier year], counted by [sales volume / revenue / number of products]. Details: [link]."',
        'foodwaste': '"In [year], [which sites] wasted [X tonnes] of food, [X%] [less/more] than in [base year], measured by weight. Of the unsold food, [X%] was [donated to named food banks] and [X%] [used as animal feed / recycled]. Details: [link]."',
        'charging': '"At the end of [year], [X] of our [Y] [stores / sites] had charging points for electric vehicles ([X] points in total), [open to the public / for employees only]. They delivered [X MWh] of electricity in [year], of which [X%] [matched with guarantees of origin]. Details: [link]."',
        'superlative': '"[Company] was the first [retailer / company / maker] in [named country or market] to [one specific, verifiable achievement], on [date]. This is based on [named source, e.g. a study or a register] that compared [which competitors or market]. It covers [what exactly]. Details: [link]."',
    },
    'nl': {
        'future': '"We streven ernaar om [concreet doel, met een cijfer: wat, hoeveel] tegen [jaar], tegenover [X] in [laatste jaar], geteld met [hoe je meet]. Het plan bestaat uit deze hoofdstappen: [stappen met data en het gereserveerde budget]. Het staat op [link] en [een onafhankelijke externe deskundige] controleert onze voortgang elke [periode] en publiceert de bevindingen."',
        'future_assortment': '"We streven ernaar het aandeel van [productgroep, bv. plantaardige of biologische producten] in [ons assortiment / onze verkoop in welk land] te verhogen van [X%] in [laatste jaar] naar [X%] tegen [jaar], geteld op [verkoopvolume / omzet / aantal producten]. Tussendoel: [X%] tegen [jaar]. ' + _tail('nl'),
        'future_buildings': '"We streven ernaar tegen [jaar] [X%] van onze nieuwe [winkels / gebouwen] te bouwen volgens [genoemde norm en niveau, bv. BREEAM Very Good of hoger], tegenover [X%] in [laatste jaar], beoordeeld door [genoemde onafhankelijke beoordelaar]. Dit betreft [alleen nieuwbouw / ook renovaties]. Tussendoel: [X%] tegen [jaar]. ' + _tail('nl'),
        'future_water': '"We streven ernaar ons waterverbruik tegen [jaar] met [X%] te verminderen, ten opzichte van [basisjaar], bij [welke vestigingen, of het hele bedrijf], gemeten in [m³ per geproduceerde eenheid / totaal m³]. Tussendoel: [X%] tegen [jaar]. ' + _tail('nl'),
        'future_sourcing': '"We streven ernaar tegen [jaar] [X%] van onze [grondstof, bv. cacao / palmolie / soja / hout] te betrekken uit [genoemd certificeringssysteem of herkomst, bv. ontbossingsvrije ketens], tegenover [X%] in [laatste jaar], herleid tot [de boerderij / plantage / het bos]. Tussendoel: [X%] tegen [jaar]. ' + _tail('nl'),
        'future_nature': '"We streven ernaar tegen [jaar] [X hectare of X bomen] [type gebied, bv. bos of wetland] te [beschermen / herstellen / planten] bij [genoemde plaats], gemeten met [methode, bv. een jaarlijkse inventarisatie door een onafhankelijke ecoloog]. Tussendoel: [X] tegen [jaar]. ' + _tail('nl'),
        'future_foodwaste': '"We streven ernaar onze voedselverspilling tegen [jaar] met [X%] te verminderen, ten opzichte van [basisjaar], gemeten in [kilo per winkel / totaal ton] bij [welke vestigingen]. Onverkocht voedsel dat overblijft wordt [geschonken aan genoemde voedselbanken / gebruikt als diervoeder / gerecycleerd]. Tussendoel: [X%] tegen [jaar]. ' + _tail('nl'),
        'assortment': '"In [jaar] was [X%] van de [producten / verkoop] in [ons assortiment / onze winkels in welk land] [productgroep, bv. plantaardig of biologisch], tegenover [X%] in [eerder jaar], geteld op [verkoopvolume / omzet / aantal producten]. Details: [link]."',
        'foodwaste': '"In [jaar] verspilden [welke vestigingen] [X ton] voedsel, [X%] [minder/meer] dan in [basisjaar], gemeten op gewicht. Van het onverkochte voedsel werd [X%] [geschonken aan genoemde voedselbanken] en [X%] [gebruikt als diervoeder / gerecycleerd]. Details: [link]."',
        'charging': '"Eind [jaar] hadden [X] van onze [Y] [winkels / vestigingen] laadpunten voor elektrische voertuigen ([X] punten in totaal), [open voor het publiek / alleen voor medewerkers]. Ze leverden in [jaar] [X MWh] elektriciteit, waarvan [X%] [gedekt door garanties van oorsprong]. Details: [link]."',
        'superlative': '"[Bedrijf] was het eerste [warenhuis / bedrijf / merk] in [genoemd land of markt] dat [één specifieke, controleerbare prestatie], op [datum]. Dit is gebaseerd op [genoemde bron, bv. een studie of register] die [welke concurrenten of markt] vergeleek. Het geldt voor [wat precies]. Details: [link]."',
    },
    'fr': {
        'future': '"Nous visons à [objectif concret, chiffré : quoi, combien] d’ici [année], contre [X] en [dernière année mesurée], mesuré avec [comment vous comptez]. Le plan comporte ces étapes principales : [étapes avec dates et budget prévu]. Il est publié sur [lien] et [un expert indépendant externe] vérifie nos progrès [tous les ans / tous les deux ans] et publie ses conclusions."',
        'future_assortment': '"Nous visons à faire passer la part de [groupe de produits, par ex. produits végétaux ou bio] dans [notre gamme / nos ventes dans quel pays] de [X %] en [dernière année mesurée] à [X %] d’ici [année], comptée en [volume de ventes / chiffre d’affaires / nombre de produits]. Objectif intermédiaire : [X %] d’ici [année]. ' + _tail('fr'),
        'future_buildings': '"Nous visons à construire [X %] de nos nouveaux [magasins / bâtiments] selon [norme et niveau cités, par ex. BREEAM Very Good ou plus] d’ici [année], contre [X %] en [dernière année mesurée], évalués par [évaluateur indépendant cité]. Cela concerne [uniquement les constructions neuves / aussi les rénovations]. Objectif intermédiaire : [X %] d’ici [année]. ' + _tail('fr'),
        'future_water': '"Nous visons à réduire notre consommation d’eau de [X %] d’ici [année], par rapport à [année de référence], sur [quels sites, ou toute l’entreprise], mesurée en [m³ par unité produite / total en m³]. Objectif intermédiaire : [X %] d’ici [année]. ' + _tail('fr'),
        'future_sourcing': '"Nous visons à nous approvisionner d’ici [année] pour [X %] de notre [matière première, par ex. cacao / soja / bois] auprès de [système de certification ou origine cités, par ex. filières sans déforestation], contre [X %] en [dernière année mesurée], avec traçabilité jusqu’à [l’exploitation / la plantation / la forêt]. Objectif intermédiaire : [X %] d’ici [année]. ' + _tail('fr'),
        'future_nature': '"Nous visons à [protéger / restaurer / planter] [X hectares ou X arbres] de [type de zone, par ex. forêt ou zone humide] à [lieu cité] d’ici [année], mesuré par [méthode, par ex. un inventaire annuel par un écologue indépendant]. Objectif intermédiaire : [X] d’ici [année]. ' + _tail('fr'),
        'future_foodwaste': '"Nous visons à réduire notre gaspillage alimentaire de [X %] d’ici [année], par rapport à [année de référence], mesuré en [kilos par magasin / total en tonnes] sur [quels sites]. Les invendus restants seront [donnés à des banques alimentaires citées / utilisés comme alimentation animale / recyclés]. Objectif intermédiaire : [X %] d’ici [année]. ' + _tail('fr'),
        'assortment': '"En [année], [X %] des [produits / ventes] de [notre gamme / nos magasins dans quel pays] étaient [groupe de produits, par ex. végétaux ou bio], contre [X %] en [année antérieure], comptés en [volume de ventes / chiffre d’affaires / nombre de produits]. Détails : [lien]."',
        'foodwaste': '"En [année], [quels sites] ont gaspillé [X tonnes] de nourriture, soit [X %] [de moins/de plus] qu’en [année de référence], mesuré au poids. Parmi les invendus, [X %] ont été [donnés à des banques alimentaires citées] et [X %] [utilisés comme alimentation animale / recyclés]. Détails : [lien]."',
        'charging': '"Fin [année], [X] de nos [Y] [magasins / sites] disposaient de bornes de recharge pour véhicules électriques ([X] bornes au total), [ouvertes au public / réservées aux employés]. Elles ont fourni [X MWh] d’électricité en [année], dont [X %] [couverts par des garanties d’origine]. Détails : [lien]."',
        'superlative': '"[Entreprise] a été la première [enseigne / entreprise / marque] de [pays ou marché cité] à [une réalisation précise et vérifiable], le [date]. Cela repose sur [source citée, par ex. une étude ou un registre] qui a comparé [quels concurrents ou marché]. Cela concerne [quoi précisément]. Détails : [lien]."',
    },
}

# ---------------------------------------------------------------------------------------------------------------------------
# Fictional examples (tokens as in rewrite_examples: {dom}, {site}, {co}, {raw} ...). The neutral "future" has none: an example
# about another topic would only confuse.
# ---------------------------------------------------------------------------------------------------------------------------
EXAMPLES = {
    'en': {
        'future': '',
        'future_assortment': '"We aim to raise the share of plant-based products in our range from 12% in 2025 to 20% by 2028, counted by number of products. Interim target: 16% by 2026. ' + _tail('en', True),
        'future_buildings': '"We aim to build 100% of our new buildings to BREEAM Very Good or higher by 2027, up from 55% in 2025, assessed by an independent BREEAM assessor. This covers new builds, not renovations. Interim target: 80% by 2026. ' + _tail('en', True),
        'future_water': '"We aim to cut the water we use at {site} by 30% per unit made by 2030, compared with 2022, measured with meter readings. Interim target: 15% by 2027. ' + _tail('en', True),
        'future_sourcing': '"We aim to source 100% of our {raw} from supply chains certified under a named scheme by 2028, up from 64% in 2025, traced back to the farm. Interim target: 80% by 2026. ' + _tail('en', True),
        'future_nature': '"We aim to restore 500 hectares of wetland near {site} by 2030, measured by a yearly survey of an independent ecologist. Interim target: 200 hectares by 2027. ' + _tail('en', True),
        'future_foodwaste': '"We aim to cut our food waste by 50% by 2030, compared with 2022, measured in kilograms per site. Unsold food that is left is donated to food banks. Interim target: 25% by 2027. ' + _tail('en', True),
        'assortment': '"In 2025, 14% of the products in our range were certified organic, up from 9% in 2022, counted by number of products. Details: {dom}/range."',
        'foodwaste': '"In 2025, {site} wasted 42 tonnes of food, 18% less than in 2022, measured by weight. Of the unsold food, 35% was donated to food banks and 20% became animal feed. Details: {dom}/food-waste."',
        'charging': '"At the end of 2025, 120 of our 300 sites had charging points for electric vehicles (840 points in total), open to the public. They delivered 2.1 GWh of electricity in 2025, of which 100% was matched with guarantees of origin. Details: {dom}/charging."',
        'superlative': '"{co} was the first company in its sector in Belgium to publish the CO2 footprint of every product it sells, on 1 March 2026. This is based on a comparison of the ten largest competitors by an independent auditor (April 2026). It covers products sold in Belgium. Details: {dom}/first."',
    },
    'nl': {
        'future': '',
        'future_assortment': '"We streven ernaar het aandeel plantaardige producten in ons assortiment te verhogen van 12% in 2025 naar 20% tegen 2028, geteld op aantal producten. Tussendoel: 16% tegen 2026. ' + _tail('nl', True),
        'future_buildings': '"We streven ernaar tegen 2027 al onze nieuwe gebouwen te bouwen volgens BREEAM Very Good of hoger, tegenover 55% in 2025, beoordeeld door een onafhankelijke BREEAM-beoordelaar. Dit betreft nieuwbouw, geen renovaties. Tussendoel: 80% tegen 2026. ' + _tail('nl', True),
        'future_water': '"We streven ernaar het water dat we gebruiken bij {site} tegen 2030 per geproduceerde eenheid met 30% te verminderen, ten opzichte van 2022, gemeten met meterstanden. Tussendoel: 15% tegen 2027. ' + _tail('nl', True),
        'future_sourcing': '"We streven ernaar tegen 2028 100% van onze {raw} te betrekken uit ketens die onder een genoemd keurmerk zijn gecertificeerd, tegenover 64% in 2025, herleid tot de boerderij. Tussendoel: 80% tegen 2026. ' + _tail('nl', True),
        'future_nature': '"We streven ernaar tegen 2030 500 hectare wetland bij {site} te herstellen, gemeten met een jaarlijkse inventarisatie door een onafhankelijke ecoloog. Tussendoel: 200 hectare tegen 2027. ' + _tail('nl', True),
        'future_foodwaste': '"We streven ernaar onze voedselverspilling tegen 2030 met 50% te verminderen, ten opzichte van 2022, gemeten in kilo per vestiging. Onverkocht voedsel dat overblijft wordt geschonken aan voedselbanken. Tussendoel: 25% tegen 2027. ' + _tail('nl', True),
        'assortment': '"In 2025 was 14% van de producten in ons assortiment biologisch gecertificeerd, tegenover 9% in 2022, geteld op aantal producten. Details: {dom}/assortiment."',
        'foodwaste': '"In 2025 verspilde {site} 42 ton voedsel, 18% minder dan in 2022, gemeten op gewicht. Van het onverkochte voedsel werd 35% geschonken aan voedselbanken en 20% werd diervoeder. Details: {dom}/voedselverspilling."',
        'charging': '"Eind 2025 hadden 120 van onze 300 vestigingen laadpunten voor elektrische voertuigen (840 punten in totaal), open voor het publiek. Ze leverden in 2025 2,1 GWh elektriciteit, waarvan 100% gedekt door garanties van oorsprong. Details: {dom}/laden."',
        'superlative': '"{co} was op 1 maart 2026 het eerste bedrijf in zijn sector in België dat de CO2-voetafdruk van elk product dat het verkoopt publiceerde. Dit is gebaseerd op een vergelijking van de tien grootste concurrenten door een onafhankelijke auditor (april 2026). Het geldt voor producten die in België worden verkocht. Details: {dom}/eerste."',
    },
    'fr': {
        'future': '',
        'future_assortment': '"Nous visons à faire passer la part de produits végétaux dans notre gamme de 12 % en 2025 à 20 % d’ici 2028, comptée en nombre de produits. Objectif intermédiaire : 16 % d’ici 2026. ' + _tail('fr', True),
        'future_buildings': '"Nous visons à construire 100 % de nos nouveaux bâtiments selon BREEAM Very Good ou plus d’ici 2027, contre 55 % en 2025, évalués par un évaluateur BREEAM indépendant. Cela concerne les constructions neuves, pas les rénovations. Objectif intermédiaire : 80 % d’ici 2026. ' + _tail('fr', True),
        'future_water': '"Nous visons à réduire de 30 % l’eau que nous utilisons à {site} par unité produite d’ici 2030, par rapport à 2022, mesuré avec les relevés de compteurs. Objectif intermédiaire : 15 % d’ici 2027. ' + _tail('fr', True),
        'future_sourcing': '"Nous visons à nous approvisionner d’ici 2028 pour 100 % de notre {raw} auprès de filières certifiées selon un label cité, contre 64 % en 2025, avec traçabilité jusqu’à l’exploitation. Objectif intermédiaire : 80 % d’ici 2026. ' + _tail('fr', True),
        'future_nature': '"Nous visons à restaurer 500 hectares de zone humide près de {site} d’ici 2030, mesuré par un inventaire annuel d’un écologue indépendant. Objectif intermédiaire : 200 hectares d’ici 2027. ' + _tail('fr', True),
        'future_foodwaste': '"Nous visons à réduire notre gaspillage alimentaire de 50 % d’ici 2030, par rapport à 2022, mesuré en kilos par site. Les invendus restants sont donnés à des banques alimentaires. Objectif intermédiaire : 25 % d’ici 2027. ' + _tail('fr', True),
        'assortment': '"En 2025, 14 % des produits de notre gamme étaient certifiés bio, contre 9 % en 2022, comptés en nombre de produits. Détails : {dom}/gamme."',
        'foodwaste': '"En 2025, {site} a gaspillé 42 tonnes de nourriture, soit 18 % de moins qu’en 2022, mesuré au poids. Parmi les invendus, 35 % ont été donnés à des banques alimentaires et 20 % sont devenus de l’alimentation animale. Détails : {dom}/gaspillage-alimentaire."',
        'charging': '"Fin 2025, 120 de nos 300 sites disposaient de bornes de recharge pour véhicules électriques (840 bornes au total), ouvertes au public. Elles ont fourni 2,1 GWh d’électricité en 2025, dont 100 % couverts par des garanties d’origine. Détails : {dom}/recharge."',
        'superlative': '"{co} a été, le 1er mars 2026, la première entreprise de son secteur en Belgique à publier l’empreinte CO2 de chaque produit qu’elle vend. Cela repose sur une comparaison des dix plus grands concurrents par un auditeur indépendant (avril 2026). Cela concerne les produits vendus en Belgique. Détails : {dom}/premier."',
    },
}

# ---------------------------------------------------------------------------------------------------------------------------
# Notes: why the wording follows the rules, and when it may be used. The future_* keys use the note of "future".
# ---------------------------------------------------------------------------------------------------------------------------
NOTES = {
    'en': {
        'assortment': "A claim about the share of a type of product in your range is only credible with the share, the way it is counted, the year and the range it covers (UCPD Articles 6 and 7). Do not let the share suggest that the whole range is more sustainable (EmpCo Annex I point 4b). Use it only with the sales or range data on file.",
        'foodwaste': "A food-waste claim is easiest to check with the amount, the unit, the base year and the sites it covers; without them it can mislead (UCPD Articles 6 and 7). Avoid 'zero waste' unless it is literally true. Use it only with the waste records and the receipts of the food banks or other recipients on file.",
        'charging': "A factual statement about installed charging points is not by itself a generic environmental claim. If you present it as a green benefit, state the number, the sites, who may use them and where the electricity comes from (UCPD Articles 6 and 7). Use it only with the installation list and the electricity data on file.",
        'superlative': "'First', 'only' or 'leading' compares you with others: it must be true for a stated market and date, and the basis must be public and still current (UCPD Articles 6 and 7). Do not use it for a legal requirement or a feature that others also have. Use it only if you hold the comparison on file.",
    },
    'nl': {
        'assortment': "Een uitspraak over het aandeel van een soort product in uw assortiment is alleen geloofwaardig met het percentage, de manier van tellen, het jaar en het assortiment dat het dekt (UCPD artikelen 6 en 7). Laat het aandeel niet doen geloven dat het hele assortiment duurzamer is (EmpCo Annex I punt 4b). Gebruik het alleen met de verkoop- of assortimentsgegevens in uw dossier.",
        'foodwaste': "Een uitspraak over voedselverspilling is het best controleerbaar met de hoeveelheid, de eenheid, het basisjaar en de vestigingen; zonder die gegevens kan ze misleiden (UCPD artikelen 6 en 7). Vermijd 'nul verspilling' tenzij het letterlijk klopt. Gebruik het alleen met de afvalregistraties en de ontvangstbewijzen van voedselbanken of andere ontvangers in uw dossier.",
        'charging': "Een feitelijke mededeling over geplaatste laadpunten is op zich geen generieke milieuclaim. Stelt u ze voor als een milieuvoordeel, vermeld dan het aantal, de vestigingen, wie ze mag gebruiken en de herkomst van de elektriciteit (UCPD artikelen 6 en 7). Gebruik het alleen met de installatielijst en de elektriciteitsgegevens in uw dossier.",
        'superlative': "'Eerste', 'enige' of 'toonaangevend' vergelijkt u met anderen: het moet waar zijn voor een genoemde markt en datum, en de basis moet openbaar en actueel zijn (UCPD artikelen 6 en 7). Gebruik het niet voor een wettelijke verplichting of een kenmerk dat anderen ook hebben. Gebruik het alleen als u de vergelijking in uw dossier hebt.",
    },
    'fr': {
        'assortment': "Une affirmation sur la part d’un type de produit dans votre gamme n’est crédible qu’avec la part, la manière de compter, l’année et la gamme concernée (UCPD articles 6 et 7). Ne laissez pas cette part suggérer que toute la gamme est plus durable (EmpCo annexe I, point 4b). Ne l’utilisez qu’avec les données de ventes ou de gamme à portée de main.",
        'foodwaste': "Une affirmation sur le gaspillage alimentaire se vérifie le mieux avec la quantité, l’unité, l’année de référence et les sites concernés ; sans ces données elle peut induire en erreur (UCPD articles 6 et 7). Évitez « zéro gaspillage » sauf si c’est littéralement vrai. Ne l’utilisez qu’avec les relevés de déchets et les reçus des banques alimentaires ou autres bénéficiaires à portée de main.",
        'charging': "Une information factuelle sur des bornes installées n’est pas en soi une allégation environnementale générique. Si vous la présentez comme un avantage écologique, indiquez le nombre, les sites, qui peut les utiliser et l’origine de l’électricité (UCPD articles 6 et 7). Ne l’utilisez qu’avec la liste des installations et les données d’électricité à portée de main.",
        'superlative': "« Premier », « seul » ou « leader » vous compare aux autres : cela doit être vrai pour un marché et une date précisés, et la base doit être publique et à jour (UCPD articles 6 et 7). Ne l’utilisez pas pour une obligation légale ou une caractéristique que d’autres ont aussi. Ne l’utilisez que si vous avez la comparaison à portée de main.",
    },
}
NOTE_ALIASES = {'future_assortment': 'future', 'future_buildings': 'future', 'future_water': 'future', 'future_sourcing': 'future', 'future_nature': 'future',
                'future_foodwaste': 'future', 'assortment': 'assortment', 'charging': 'charging'}


# ---------------------------------------------------------------------------------------------------------------------------
# Saving energy is another subject than the share of renewable electricity
# ---------------------------------------------------------------------------------------------------------------------------
TEMPLATES['en'].update({
    'energysaving': '"In [year], we used [X kWh] of energy at [which sites, or the whole company], [X%] [less/more] than in [base year], measured by [meter readings / energy invoices]. This covers [electricity / heating / fuel]. The measures behind it were [named measures, e.g. LED lighting, heat recovery]. Details: [link]."',
    'future_energysaving': '"We aim to cut our energy use by [X%] by [year], compared with [base year], at [which sites, or the whole company], measured in [kWh per m² / total kWh]. Interim target: [X%] by [year]. ' + _tail('en'),
})
TEMPLATES['nl'].update({
    'energysaving': '"In [jaar] gebruikten we [X kWh] energie bij [welke vestigingen, of het hele bedrijf], [X%] [minder/meer] dan in [basisjaar], gemeten met [meterstanden / energiefacturen]. Dit betreft [elektriciteit / verwarming / brandstof]. De maatregelen erachter waren [genoemde maatregelen, bv. ledverlichting, warmteterugwinning]. Details: [link]."',
    'future_energysaving': '"We streven ernaar ons energiegebruik tegen [jaar] met [X%] te verminderen, ten opzichte van [basisjaar], bij [welke vestigingen, of het hele bedrijf], gemeten in [kWh per m² / totaal kWh]. Tussendoel: [X%] tegen [jaar]. ' + _tail('nl'),
})
TEMPLATES['fr'].update({
    'energysaving': '"En [année], nous avons consommé [X kWh] d’énergie sur [quels sites, ou toute l’entreprise], soit [X %] [de moins/de plus] qu’en [année de référence], mesuré avec [relevés de compteurs / factures d’énergie]. Cela concerne [l’électricité / le chauffage / les carburants]. Les mesures derrière ce résultat : [mesures citées, par ex. éclairage LED, récupération de chaleur]. Détails : [lien]."',
    'future_energysaving': '"Nous visons à réduire notre consommation d’énergie de [X %] d’ici [année], par rapport à [année de référence], sur [quels sites, ou toute l’entreprise], mesurée en [kWh par m² / total en kWh]. Objectif intermédiaire : [X %] d’ici [année]. ' + _tail('fr'),
})
EXAMPLES['en'].update({
    'energysaving': '"In 2025, {site} used 4.1 GWh of energy, 12% less than in 2022, measured with meter readings. This covers electricity and heating. The measures behind it were LED lighting and heat recovery. Details: {dom}/energy-use."',
    'future_energysaving': '"We aim to cut the energy use of {site} by 25% by 2030, compared with 2022, measured in kWh per m². Interim target: 12% by 2027. ' + _tail('en', True),
})
EXAMPLES['nl'].update({
    'energysaving': '"In 2025 gebruikte {site} 4,1 GWh energie, 12% minder dan in 2022, gemeten met meterstanden. Dit betreft elektriciteit en verwarming. De maatregelen erachter waren ledverlichting en warmteterugwinning. Details: {dom}/energieverbruik."',
    'future_energysaving': '"We streven ernaar het energiegebruik van {site} tegen 2030 met 25% te verminderen, ten opzichte van 2022, gemeten in kWh per m². Tussendoel: 12% tegen 2027. ' + _tail('nl', True),
})
EXAMPLES['fr'].update({
    'energysaving': '"En 2025, {site} a consommé 4,1 GWh d’énergie, soit 12 % de moins qu’en 2022, mesuré avec les relevés de compteurs. Cela concerne l’électricité et le chauffage. Les mesures derrière ce résultat : éclairage LED et récupération de chaleur. Détails : {dom}/consommation-energie."',
    'future_energysaving': '"Nous visons à réduire de 25 % la consommation d’énergie de {site} d’ici 2030, par rapport à 2022, mesurée en kWh par m². Objectif intermédiaire : 12 % d’ici 2027. ' + _tail('fr', True),
})
NOTES['en']['energysaving'] = "'Energy-saving' on its own is generic wording (EmpCo Annex I point 4a) unless it is specified on the same medium. The amount, the unit, the base year and the sites are a good way to specify it. Use it only with the meter data or energy invoices on file."
NOTES['nl']['energysaving'] = "'Energiebesparend' alleen is generieke taal (EmpCo Annex I punt 4a) tenzij ze op hetzelfde medium wordt gespecificeerd. De hoeveelheid, de eenheid, het basisjaar en de vestigingen zijn daarvoor een goede manier. Gebruik het alleen met de meterstanden of energiefacturen in uw dossier."
NOTES['fr']['energysaving'] = "« Économe en énergie » seul est une formule générique (EmpCo annexe I, point 4a) sauf si elle est précisée sur le même support. La quantité, l’unité, l’année de référence et les sites permettent de la préciser. Ne l’utilisez qu’avec les relevés de compteurs ou les factures d’énergie à portée de main."
NOTE_ALIASES['future_energysaving'] = 'future'


# ---------------------------------------------------------------------------------------------------------------------------
# v101.32: energy a company sells or generates (not the electricity it uses), avoided emissions (not its own emissions) and
# what can be recycled (not how much recycled material was used)
# ---------------------------------------------------------------------------------------------------------------------------
TEMPLATES['en'].update({
    'energysupply': '"In [year], [X%] of the electricity we [sold to our customers / generated] came from [renewable source, e.g. wind or solar], shown by [for what we sold: the guarantees of origin used for it / for what we generated: the metered output]. This covers [which product, customers or country]. The other [X%] came from [source]. Details: [link]."',
    'future_energysupply': '"We aim to raise the share of [renewable source, e.g. wind or solar] in the electricity we [sell / generate] to [X%] by [year], up from [X%] in [latest year]. Interim target: [X%] by [year]. ' + _tail('en'),
    'avoided': '"In [year], [what causes it, e.g. our wind farms / this product] avoided an estimated [X tonnes CO2e] compared with [named reference, e.g. the average emissions of the Belgian grid], calculated with [name of the method]. Our own emissions were [X tonnes CO2e]; avoided emissions are not deducted from them. Details: [link]."',
    'future_avoided': '"We aim to avoid [X tonnes CO2e] by [year] with [what causes it, e.g. our wind farms / this product], compared with [named reference], calculated with [name of the method]. We report this separately from our own emissions. Interim target: [X tonnes CO2e] by [year]. ' + _tail('en'),
    'recyclable': '"[X%] of [which part, e.g. this product, by weight] can be recycled in [named countries or collection systems], based on [name of the test or study, date]. This does not apply to [which parts], which are [what happens to them]. Details: [link]."',
})
TEMPLATES['nl'].update({
    'energysupply': '"In [jaar] kwam [X%] van de elektriciteit die we [aan onze klanten verkochten / opwekten] uit [hernieuwbare bron, bv. wind of zon], aangetoond met [voor wat we verkochten: de ingeleverde garanties van oorsprong / voor wat we opwekten: de gemeten productie]. Dit geldt voor [welk product, welke klanten of welk land]. De overige [X%] kwam uit [bron]. Details: [link]."',
    'future_energysupply': '"We streven ernaar het aandeel [hernieuwbare bron, bv. wind of zon] in de elektriciteit die we [verkopen / opwekken] tegen [jaar] te verhogen tot [X%], tegenover [X%] in [laatste jaar]. Tussendoel: [X%] tegen [jaar]. ' + _tail('nl'),
    'avoided': '"In [jaar] werd door [oorzaak, bv. onze windparken / dit product] naar schatting [X ton CO2e] vermeden ten opzichte van [genoemde referentie, bv. de gemiddelde uitstoot van het Belgische net], berekend met [naam van de methode]. Onze eigen uitstoot was [X ton CO2e]; de vermeden uitstoot is daar niet van afgetrokken. Details: [link]."',
    'future_avoided': '"We streven ernaar tegen [jaar] [X ton CO2e] te vermijden met [oorzaak, bv. onze windparken / dit product], ten opzichte van [genoemde referentie], berekend met [naam van de methode]. We rapporteren dit apart van onze eigen uitstoot. Tussendoel: [X ton CO2e] tegen [jaar]. ' + _tail('nl'),
    'recyclable': '"[X%] van [welk deel, bv. dit product, op gewicht] kan worden gerecycleerd in [genoemde landen of inzamelsystemen], op basis van [naam van de test of studie, datum]. Dit geldt niet voor [welke onderdelen]: die worden [wat ermee gebeurt]. Details: [link]."',
})
TEMPLATES['fr'].update({
    'energysupply': '"En [année], [X %] de l’électricité que nous avons [vendue à nos clients / produite] provenait de [source renouvelable, par ex. éolien ou solaire], ce que montrent [pour ce que nous avons vendu : les garanties d’origine utilisées / pour notre production : les relevés de compteurs]. Cela concerne [quel produit, quels clients ou quel pays]. Les [X %] restants provenaient de [source]. Détails : [lien]."',
    'future_energysupply': '"Nous visons à porter d’ici [année] à [X %] la part de [source renouvelable, par ex. éolien ou solaire] dans l’électricité que nous [vendons / produisons], contre [X %] en [dernière année mesurée]. Objectif intermédiaire : [X %] d’ici [année]. ' + _tail('fr'),
    'avoided': '"En [année], environ [X tonnes CO2e] ont été évitées grâce à [cause, par ex. nos parcs éoliens / ce produit], par rapport à [référence nommée, par ex. les émissions moyennes du réseau belge], selon [nom de la méthode]. Nos propres émissions étaient de [X tonnes CO2e] ; les émissions évitées n’en sont pas déduites. Détails : [lien]."',
    'future_avoided': '"Nous visons à éviter d’ici [année] [X tonnes CO2e] grâce à [cause, par ex. nos parcs éoliens / ce produit], par rapport à [référence nommée], selon [nom de la méthode]. Nous publions ce chiffre séparément de nos propres émissions. Objectif intermédiaire : [X tonnes CO2e] d’ici [année]. ' + _tail('fr'),
    'recyclable': '"[X %] de [quelle partie, par ex. ce produit, en poids] peut être recyclé dans [pays ou systèmes de collecte cités], selon [nom du test ou de l’étude, date]. Cela ne concerne pas [quelles parties], qui sont [ce qu’elles deviennent]. Détails : [lien]."',
})
EXAMPLES['en'].update({
    'energysupply': '"In 2025, 82% of the electricity Brightgrid Energy sold to its customers came from wind and solar, shown by guarantees of origin. This covers all contracts in Belgium. The other 18% came from gas. Details: brightgrid.example/mix."',
    'future_energysupply': '"We aim to raise the share of wind and solar in the electricity we sell to 95% by 2030, up from 82% in 2025. Interim target: 88% by 2027. ' + _tail('en', True).replace('{dom}', 'brightgrid.example'),
    'avoided': '"In 2025, the wind farms of Brightgrid Energy avoided an estimated 310,000 tonnes CO2e compared with the average emissions of the Belgian grid, calculated with the GHG Protocol guidelines for grid-connected electricity projects. Our own emissions were 4,200 tonnes CO2e; avoided emissions are not deducted from them. Details: brightgrid.example/avoided."',
    'future_avoided': '"We aim to avoid 400,000 tonnes CO2e by 2030 with our wind farms, compared with the average emissions of the Belgian grid, calculated with GHG Protocol guidelines. We report this separately from our own emissions. Interim target: 350,000 tonnes by 2027. ' + _tail('en', True).replace('{dom}', 'brightgrid.example'),
    'recyclable': '"87% of the Ferrum X200 component, by weight, can be recycled at metal recyclers in Belgium and the Netherlands, based on a test by an independent laboratory in April 2026. This does not apply to the rubber seals, which are burned for energy. Details: ferrum.example/x200."',
})
EXAMPLES['nl'].update({
    'energysupply': '"In 2025 kwam 82% van de elektriciteit die Brightgrid Energy aan klanten verkocht uit wind en zon, aangetoond met garanties van oorsprong. Dit geldt voor alle contracten in België. De overige 18% kwam uit gas. Details: brightgrid.example/mix."',
    'future_energysupply': '"We streven ernaar het aandeel wind en zon in de elektriciteit die we verkopen tegen 2030 te verhogen tot 95%, tegenover 82% in 2025. Tussendoel: 88% tegen 2027. ' + _tail('nl', True).replace('{dom}', 'brightgrid.example'),
    'avoided': '"In 2025 werd door de windparken van Brightgrid Energy naar schatting 310.000 ton CO2e vermeden ten opzichte van de gemiddelde uitstoot van het Belgische net, berekend met de richtlijnen van het GHG Protocol voor elektriciteitsprojecten op het net. Onze eigen uitstoot was 4.200 ton CO2e; de vermeden uitstoot is daar niet van afgetrokken. Details: brightgrid.example/vermeden."',
    'future_avoided': '"We streven ernaar tegen 2030 400.000 ton CO2e te vermijden met onze windparken, ten opzichte van de gemiddelde uitstoot van het Belgische net, berekend met de richtlijnen van het GHG Protocol. We rapporteren dit apart van onze eigen uitstoot. Tussendoel: 350.000 ton CO2e tegen 2027. ' + _tail('nl', True).replace('{dom}', 'brightgrid.example'),
    'recyclable': '"87% van het Ferrum X200-onderdeel, op gewicht, kan worden gerecycleerd bij metaalrecyclers in België en Nederland, op basis van een test door een onafhankelijk laboratorium in april 2026. Dit geldt niet voor de rubberen afdichtingen: die worden verbrand voor energie. Details: ferrum.example/x200."',
})
EXAMPLES['fr'].update({
    'energysupply': '"En 2025, 82 % de l’électricité que Brightgrid Energy a vendue à ses clients provenait de l’éolien et du solaire, ce que montrent des garanties d’origine. Cela concerne tous les contrats en Belgique. Les 18 % restants provenaient du gaz. Détails : brightgrid.example/mix."',
    'future_energysupply': '"Nous visons à porter d’ici 2030 à 95 % la part de l’éolien et du solaire dans l’électricité que nous vendons, contre 82 % en 2025. Objectif intermédiaire : 88 % d’ici 2027. ' + _tail('fr', True).replace('{dom}', 'brightgrid.example'),
    'avoided': '"En 2025, environ 310 000 tonnes CO2e ont été évitées grâce aux parcs éoliens de Brightgrid Energy, par rapport aux émissions moyennes du réseau belge, selon les lignes directrices du GHG Protocol pour les projets électriques raccordés au réseau. Nos propres émissions étaient de 4 200 tonnes CO2e ; les émissions évitées n’en sont pas déduites. Détails : brightgrid.example/evitees."',
    'future_avoided': '"Nous visons à éviter d’ici 2030 400 000 tonnes CO2e grâce à nos parcs éoliens, par rapport aux émissions moyennes du réseau belge, selon les lignes directrices du GHG Protocol. Ce chiffre est publié à part de nos propres émissions. Objectif intermédiaire : 350 000 tonnes CO2e d’ici 2027. ' + _tail('fr', True).replace('{dom}', 'brightgrid.example'),
    'recyclable': '"87 % du composant Ferrum X200, en poids, peut être recyclé chez les recycleurs de métaux en Belgique et aux Pays-Bas, selon un test d’un laboratoire indépendant en avril 2026. Cela ne concerne pas les joints en caoutchouc, qui sont brûlés pour produire de l’énergie. Détails : ferrum.example/x200."',
})
NOTES['en'].update({
    'energysupply': "A claim about the energy you sell or generate must say which share is renewable, how that is proven, and which product or customers it covers (UCPD Articles 6 and 7). Do not let one green tariff speak for everything you sell (EmpCo Annex I point 4b). Use it only with the guarantees of origin or the metered output on file.",
    'avoided': "Avoided emissions are an estimate compared with a reference, not a cut in your own emissions: name the reference and the method, and show your own emissions next to it (UCPD Articles 6 and 7). Never use them to call a product climate neutral (EmpCo Annex I point 4c). Use it only with the calculation on file.",
    'recyclable': "'Recyclable' must say which part, where it can really be recycled and how that was tested (UCPD Article 6; EmpCo Annex I point 4b when only a part of it is recyclable). What is only possible in theory is not enough. Use it only with the test or study on file.",
})
NOTES['nl'].update({
    'energysupply': "Een uitspraak over de energie die u verkoopt of opwekt moet zeggen welk aandeel hernieuwbaar is, hoe dat is aangetoond en voor welk product of welke klanten het geldt (UCPD artikelen 6 en 7). Laat één groen tarief niet spreken voor alles wat u verkoopt (EmpCo Annex I punt 4b). Gebruik het alleen met de garanties van oorsprong of de gemeten productie in uw dossier.",
    'avoided': "Vermeden uitstoot is een schatting ten opzichte van een referentie, geen daling van uw eigen uitstoot: noem de referentie en de methode en zet uw eigen uitstoot ernaast (UCPD artikelen 6 en 7). Gebruik het nooit om een product klimaatneutraal te noemen (EmpCo Annex I punt 4c). Gebruik het alleen met de berekening in uw dossier.",
    'recyclable': "'Recycleerbaar' moet zeggen welk deel, waar het echt kan worden gerecycleerd en hoe dat is getest (UCPD artikel 6; EmpCo Annex I punt 4b als maar een deel recycleerbaar is). Wat alleen in theorie kan, volstaat niet. Gebruik het alleen met de test of studie in uw dossier.",
})
NOTES['fr'].update({
    'energysupply': "Une affirmation sur l’énergie que vous vendez ou produisez doit dire quelle part est renouvelable, comment cela est prouvé et quel produit ou quels clients sont concernés (UCPD articles 6 et 7). Une offre verte ne peut pas valoir pour tout ce que vous vendez (EmpCo annexe I, point 4b). Ne l’utilisez qu’avec les garanties d’origine ou les relevés de production à portée de main.",
    'avoided': "Les émissions évitées sont une estimation par rapport à une référence, pas une baisse de vos propres émissions : nommez la référence et la méthode et indiquez vos propres émissions à côté (UCPD articles 6 et 7). Ne les utilisez jamais pour dire qu’un produit est neutre en carbone (EmpCo annexe I, point 4c). Ne l’utilisez qu’avec le calcul à portée de main.",
    'recyclable': "« Recyclable » doit préciser quelle partie, où elle peut réellement être recyclée et comment cela a été testé (UCPD article 6 ; EmpCo annexe I, point 4b si seule une partie est recyclable). Une possibilité théorique ne suffit pas. Ne l’utilisez qu’avec le test ou l’étude à portée de main.",
})
# v101.34: "in the green top 3 of Belgium" -- a place in a ranking made by someone else
TEMPLATES['en']['ranking'] = '"[Company or product] ranked [place, e.g. third] in the [year] [name of the ranking] by [organisation], with a score of [score, e.g. 19/20]. The ranking compared [what and whom, e.g. the electricity mix of 25 Belgian suppliers]. Details: [link to the ranking]."'
TEMPLATES['nl']['ranking'] = '"[Bedrijf of product] behaalde de [plaats, bv. derde plaats] in het [naam van het klassement] [jaar] van [organisatie], met een score van [score, bv. 19/20]. Het klassement vergeleek [wat en wie, bv. de stroommix van 25 Belgische leveranciers]. Details: [link naar het klassement]."'
TEMPLATES['fr']['ranking'] = '"[Entreprise ou produit] a obtenu la [place, par ex. troisième place] du [nom du classement] [année] de [organisation], avec un score de [score, par ex. 19/20]. Le classement a comparé [quoi et qui, par ex. le mix électrique de 25 fournisseurs belges]. Détails : [lien vers le classement]."'
EXAMPLES['en']['ranking'] = '"Brightgrid Energy ranked second in the 2026 green electricity ranking by an independent consumer organisation, with a score of 17/20. The ranking compared the electricity mix and the investments in renewable power of 25 suppliers. Details: {dom}/ranking."'
EXAMPLES['nl']['ranking'] = '"Brightgrid Energy behaalde de tweede plaats in het groene-stroomklassement 2026 van een onafhankelijke consumentenorganisatie, met een score van 17/20. Het klassement vergeleek de stroommix en de investeringen in hernieuwbare stroom van 25 leveranciers. Details: {dom}/klassement."'
EXAMPLES['fr']['ranking'] = '"Brightgrid Energy a obtenu la deuxième place du classement de l’électricité verte 2026 d’une organisation de consommateurs indépendante, avec un score de 17/20. Le classement a comparé le mix électrique et les investissements renouvelables de 25 fournisseurs. Détails : {dom}/classement."'
NOTES['en']['ranking'] = "A place in a ranking is a comparison and is judged case by case (UCPD Articles 6 and 7). Say in the same sentence who made the ranking, in which year, what it compared and your score, and link to it. Use it only while it is the latest edition."
NOTES['nl']['ranking'] = "Een plaats in een klassement is een vergelijking en wordt geval per geval beoordeeld (UCPD artikelen 6 en 7). Zeg in dezelfde zin wie het klassement maakte, in welk jaar, wat het vergeleek en uw score, en link ernaar. Gebruik het alleen zolang het de laatste editie is."
NOTES['fr']['ranking'] = "Une place dans un classement est une comparaison et est jugée au cas par cas (UCPD articles 6 et 7). Dites dans la même phrase qui a établi le classement, en quelle année, ce qu’il a comparé et votre score, et mettez un lien. Ne l’utilisez que tant qu’il s’agit de la dernière édition."

# v101.34: "the value we create flows back to society, financially and socially" -- money that goes to owners, members or residents
TEMPLATES['en']['sharedvalue'] = '"In [year], [amount or X%] of our [profit / dividends] went to [who, e.g. the municipalities that own shares / the members of our cooperatives]. [Number] [local residents / members] hold shares in [which projects]. Details: [link]."'
TEMPLATES['nl']['sharedvalue'] = '"In [jaar] ging [bedrag of X%] van onze [winst / dividenden] naar [wie, bv. de gemeenten die aandeelhouder zijn / de leden van onze coöperaties]. [Aantal] [omwonenden / leden] hebben aandelen in [welke projecten]. Details: [link]."'
TEMPLATES['fr']['sharedvalue'] = '"En [année], [montant ou X %] de nos [bénéfices / dividendes] est allé à [qui, par ex. les communes actionnaires / les membres de nos coopératives]. [Nombre] [riverains / membres] détiennent des parts dans [quels projets]. Détails : [lien]."'
EXAMPLES['en']['sharedvalue'] = '"In 2025, €4.2 million of our dividends went to the 40 municipalities that own shares in Brightgrid Energy. 2,300 local residents hold shares in our wind farms through two cooperatives. Details: {dom}/shareholders."'
EXAMPLES['nl']['sharedvalue'] = '"In 2025 ging 4,2 miljoen euro van onze dividenden naar de 40 gemeenten die aandeelhouder zijn van Brightgrid Energy. 2.300 omwonenden hebben via twee coöperaties aandelen in onze windparken. Details: {dom}/aandeelhouders."'
EXAMPLES['fr']['sharedvalue'] = '"En 2025, 4,2 millions d’euros de nos dividendes sont allés aux 40 communes actionnaires de Brightgrid Energy. 2 300 riverains détiennent des parts de nos parcs éoliens via deux coopératives. Détails : {dom}/actionnaires."'
NOTES['en']['sharedvalue'] = "A claim that the value you create flows back to society is judged case by case (UCPD Articles 6 and 7): say how much, to whom and in which year. Use it only with the annual accounts or the dividend figures on file."
NOTES['nl']['sharedvalue'] = "Een uitspraak dat de waarde die u creëert terugvloeit naar de samenleving wordt geval per geval beoordeeld (UCPD artikelen 6 en 7): zeg hoeveel, naar wie en in welk jaar. Gebruik ze alleen met de jaarrekening of de cijfers over dividenden in uw dossier."
NOTES['fr']['sharedvalue'] = "Une affirmation selon laquelle la valeur que vous créez revient à la société est jugée au cas par cas (UCPD articles 6 et 7) : dites combien, à qui et en quelle année. Ne l’utilisez qu’avec les comptes annuels ou les chiffres des dividendes à portée de main."

# v101.34: "the rest is recycled" -- what happens to products or materials after use
TEMPLATES['en']['endoflife'] = '"Of the [what, e.g. turbines or devices] we [took back / dismantled] in [year], [X%] by weight was reused and [X%] recycled by [processor]. The remaining [X%] was [what happened to it, e.g. burnt with energy recovery], as shown in [report or certificate of the processor]. Details: [link]."'
TEMPLATES['nl']['endoflife'] = '"Van de [wat, bv. windturbines of toestellen] die we in [jaar] [terugnamen / ontmantelden], werd [X%] van het gewicht hergebruikt en [X%] gerecycleerd door [verwerker]. De overige [X%] werd [wat ermee gebeurde, bv. verbrand met energierecuperatie], volgens [verslag of attest van de verwerker]. Details: [link]."'
TEMPLATES['fr']['endoflife'] = '"Sur les [quoi, par ex. éoliennes ou appareils] que nous avons [repris / démantelés] en [année], [X %] du poids a été réutilisé et [X %] recyclé par [opérateur]. Les [X %] restants ont été [ce qu’ils sont devenus, par ex. incinérés avec récupération d’énergie], selon [rapport ou attestation de l’opérateur]. Détails : [lien]."'
EXAMPLES['en']['endoflife'] = '"Of the 1,200 devices we took back in 2025, 30% by weight was reused and 58% recycled by a licensed processor. The remaining 12% was burnt with energy recovery, as shown in the annual certificate of the processor. Details: {dom}/take-back."'
EXAMPLES['nl']['endoflife'] = '"Van de 1.200 toestellen die we in 2025 terugnamen, werd 30% van het gewicht hergebruikt en 58% gerecycleerd door een erkende verwerker. De overige 12% werd verbrand met energierecuperatie, volgens het jaarattest van de verwerker. Details: {dom}/terugname."'
EXAMPLES['fr']['endoflife'] = '"Sur les 1 200 appareils que nous avons repris en 2025, 30 % du poids a été réutilisé et 58 % recyclé par un opérateur agréé. Les 12 % restants ont été incinérés avec récupération d’énergie, selon l’attestation annuelle de l’opérateur. Détails : {dom}/reprise."'
NOTES['en']['endoflife'] = "A statement that products or materials are reused or recycled after use is judged case by case (UCPD Articles 6 and 7): say how much, by whom and how you know it. Do not suggest that everything is recycled when part of it is burnt or dumped. Use it only with the records of the processor on file."
NOTES['nl']['endoflife'] = "Een uitspraak dat producten of materialen na gebruik worden hergebruikt of gerecycleerd wordt geval per geval beoordeeld (UCPD artikelen 6 en 7): zeg hoeveel, door wie en hoe u het weet. Laat niet uitschijnen dat alles wordt gerecycleerd als een deel wordt verbrand of gestort. Gebruik het alleen met de gegevens van de verwerker in uw dossier."
NOTES['fr']['endoflife'] = "Une affirmation selon laquelle des produits ou matériaux sont réutilisés ou recyclés après usage est jugée au cas par cas (UCPD articles 6 et 7) : dites combien, par qui et comment vous le savez. Ne laissez pas croire que tout est recyclé si une partie est incinérée ou mise en décharge. Ne l’utilisez qu’avec les données de l’opérateur à portée de main."

# v101.33: "no incidents of forced labour were reported"
TEMPLATES['en']['incidents'] = '"In [year] we received [number] reports of [what, e.g. forced labour, child labour or discrimination] through [reporting channel, e.g. our confidential reporting line]. The channel is open to [who, e.g. our own staff / staff of direct suppliers]. That year we also checked [number or X%] of [which sites or suppliers] through [how, e.g. audits / interviews with workers]. We did not check [what]. Details: [link]."'
TEMPLATES['nl']['incidents'] = '"In [jaar] kregen we [aantal] meldingen over [wat, bv. dwangarbeid, kinderarbeid of discriminatie] via [meldkanaal, bv. onze vertrouwelijke meldlijn]. Het kanaal staat open voor [wie, bv. onze eigen medewerkers / medewerkers van directe leveranciers]. Dat jaar controleerden we ook [aantal of X%] van [welke vestigingen of leveranciers] via [hoe, bv. audits / gesprekken met werknemers]. Niet gecontroleerd: [wat]. Details: [link]."'
TEMPLATES['fr']['incidents'] = '"En [année], nous avons reçu [nombre] signalements concernant [quoi, par ex. le travail forcé, le travail des enfants ou la discrimination] via [canal, par ex. notre ligne de signalement confidentielle]. Ce canal est ouvert à [qui, par ex. notre personnel / le personnel des fournisseurs directs]. La même année, nous avons aussi contrôlé [nombre ou X %] de [quels sites ou fournisseurs] par [comment, par ex. des audits]. Non contrôlé : [quoi]. Détails : [lien]."'
EXAMPLES['en']['incidents'] = '"In 2025 we received no reports of forced labour or discrimination through our confidential reporting line. The line is open to our own staff and to the staff of direct suppliers. That year we also checked 40 of our 52 direct suppliers through interviews with workers. We did not check their own suppliers. Details: {dom}/report."'
EXAMPLES['nl']['incidents'] = '"In 2025 kregen we geen meldingen over dwangarbeid of discriminatie via onze vertrouwelijke meldlijn. De lijn staat open voor onze eigen medewerkers en voor medewerkers van directe leveranciers. Dat jaar controleerden we ook 40 van onze 52 directe leveranciers via gesprekken met werknemers. Niet gecontroleerd: hun eigen leveranciers. Details: {dom}/report."'
EXAMPLES['fr']['incidents'] = '"En 2025, nous n’avons reçu aucun signalement de travail forcé ou de discrimination via notre ligne confidentielle. Elle est ouverte à notre personnel et à celui de nos fournisseurs directs. La même année, nous avons aussi contrôlé 40 de nos 52 fournisseurs directs par des entretiens avec les travailleurs. Non contrôlé : leurs propres fournisseurs. Détails : {dom}/report."'
NOTES['en']['incidents'] = "A figure about reported incidents is judged case by case (UCPD Articles 6 and 7): it must not suggest that forced labour does not exist in your chain. Give the year, the people covered and the checks next to the figure. Use it only with the register of reports and the audit records on file."
NOTES['nl']['incidents'] = "Een cijfer over gemelde incidenten wordt geval per geval beoordeeld (UCPD artikelen 6 en 7): het mag niet doen geloven dat er in uw keten geen dwangarbeid bestaat. Zet het jaar, de betrokken mensen en de controles bij het cijfer. Gebruik het alleen met het register van meldingen en de auditverslagen in uw dossier."
NOTES['fr']['incidents'] = "Un chiffre sur les incidents signalés est jugé au cas par cas (UCPD articles 6 et 7) : il ne doit pas laisser croire que le travail forcé n’existe pas dans votre chaîne. Indiquez l’année, les personnes couvertes et les contrôles à côté du chiffre. Ne l’utilisez qu’avec le registre des signalements et les rapports d’audit à portée de main."
NOTE_ALIASES['future_energysupply'] = 'future'
NOTE_ALIASES['future_avoided'] = 'future'


def install(rewrite_examples):
    """Adds the topic wordings to rewrite_examples (English) and to its Dutch and French modules."""
    rewrite_examples.EXAMPLES.update(EXAMPLES['en'])
    rewrite_examples.NOTES.update(NOTES['en'])
    rewrite_examples.NOTE_ALIASES.update({k: v for k, v in NOTE_ALIASES.items() if k.startswith('future_')})
    packs = {'nl': rewrite_examples._nl, 'fr': rewrite_examples._fr}
    for lang, mod in packs.items():
        mod.EXAMPLES.update(EXAMPLES[lang])
        mod.NOTES.update(NOTES[lang])
        mod.TEMPLATES.update(TEMPLATES[lang])
    # a sector example of the neutral future wording would be about emissions again: the neutral wording has no example
    for pack in (rewrite_examples.OVERRIDES, rewrite_examples._nl.OVERRIDES, rewrite_examples._fr.OVERRIDES):
        for sector in pack.values():
            sector.pop('future', None)
