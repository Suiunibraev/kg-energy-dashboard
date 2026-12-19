# DALA interface glossary (English · Russian · Kyrgyz)

**Status: DRAFT. None of the Russian or Kyrgyz terms has been reviewed by a native speaker.**
They were written by Claude (an AI) on 2026-12-18 so the interface mechanics could be built and
tested. Before any grower sees them, a native Kyrgyz speaker and a native Russian speaker who know
farming and irrigation terms should review this table and the catalogues in
`frontend/lib/i18n/{ru,ky}.ts`. No translation service was used. In the interface, a "draft" /
"черновик" / "долбоор" marker next to the language picker says the same.

How to use: keep one term per concept across the whole interface. When a reviewer changes a term
here, change it everywhere in the catalogue (search for the old word). Do not translate user data:
field and farm names, notes, ids, numbers and dates entered by the user are shown exactly as typed.

## Core terms

| Concept | English | Russian (draft) | Kyrgyz (draft) | Notes for the reviewer |
| --- | --- | --- | --- | --- |
| Product page | My Land | Моя земля | Менин жерим | |
| Field | field | поле | талаа | Kyrgyz noun stays singular after a number: "3 талаа". |
| Farm (holding) | farm | хозяйство | чарба | Is "дыйкан чарбасы" better for a family farm? |
| Area | area | площадь | аянт | |
| Hectare | ha | га | га | |
| Boundary | boundary | граница | чек | Alternative: "чек ара" is a state border; avoided. |
| Corner / vertex | corner | угол | бурч | |
| Land type | land type | тип земли | жер түрү | |
| Crop | crop | культура | өсүмдүк | Kyrgyz "эгин" means grain crops only; "өсүмдүк" chosen as neutral. |
| Planting date | planting date | дата посева | себүү күнү | For potatoes "отургузуу" may be more natural. |
| Irrigation | irrigation | полив | сугат | |
| Rain-fed | rain-fed | богара | кайрак | Both are standard regional terms; please confirm. |
| Furrow irrigation | furrow | по бороздам | арык менен | |
| Flood / basin | flood / basin | затопление / чеки | басып сугаруу | |
| Sprinkler | sprinkler | дождевание | чачыратып сугаруу | |
| Drip | drip | капельный | тамчылатып сугаруу | |
| Pasture | pasture | пастбище | жайыт | |
| Orchard | orchard | сад | бак | |
| Greenhouse | greenhouse | теплица | жылыткана | |
| Wheat / spring wheat | wheat / spring wheat | пшеница / яровая пшеница | буудай / жаздык буудай | |
| Barley | barley | ячмень | арпа | |
| Maize | maize | кукуруза | жүгөрү | |
| Potatoes | potatoes | картофель | картошка | |
| Cotton | cotton | хлопок | пахта | |
| Rice | rice | рис | күрүч | |
| Alfalfa | alfalfa | люцерна | беде | |
| Vegetables | vegetables | овощи | жашылчалар | |

## Water and soil terms

| Concept | English | Russian (draft) | Kyrgyz (draft) | Notes |
| --- | --- | --- | --- | --- |
| Root zone | root zone | корневая зона | тамыр катмары | |
| Depletion (below field capacity) | depletion | дефицит (влаги) | нымдын жетишсиздиги | Technical; the UI always adds "mm below field capacity". |
| Field capacity | field capacity | полевая влагоёмкость | талаа нымдуулук сыйымдуулугу | Standard Russian agronomy term (ПВ). Kyrgyz needs expert review. |
| Wilting point | wilting point | влажность завядания | солуу чекити | |
| Stress starts (RAW) | stress starts (RAW) | начало стресса (RAW) | стресстин башталышы (RAW) | RAW kept as the FAO-56 symbol. |
| Reference evapotranspiration ET₀ | ET₀ | эталонная эвапотранспирация ET₀ | таяныч эвапотранспирация ET₀ | |
| Net / gross irrigation | net / gross | нетто / брутто | таза / брутто | |
| Irrigation efficiency | efficiency | КПД полива | сугаттын натыйжалуулугу | |
| Rotation days (water turn) | rotation days | дни очереди | кезек күндөрү | Matches the canal turn system ("очередь"/"кезек"). |
| Shortage | shortage | нехватка влаги | ным жетишсиздиги | |
| Forecast | forecast | прогноз | болжол | |
| Observation | observation | наблюдение | байкоо | |
| Model estimate | model estimate | модельная оценка | модель баасы | |
| Data saver | data saver | экономия трафика | трафикти үнөмдөө | |

## Conventions

- **Numbers:** Russian and Kyrgyz use a decimal comma and a no-break space as the group separator
  (`1 234,57 га`). English uses `1,234.57 ha`. Coordinates always use a decimal point and N/E
  letters in every language so they can be pasted into other tools.
- **Typing numbers:** analysis inputs accept either a comma or a point (`0,3` or `0.3`).
- **Dates:** English `15 Apr 2026`; Russian `15 апр. 2026 г.`; Kyrgyz `15.04.2026`. Kyrgyz month
  names are missing from browser locale data (Chromium falls back to English), so Kyrgyz uses the
  numeric form. Model dates inside sentences (for example "short of water from 2026-07-23") stay
  ISO so they match the charts.
- **Plurals:** Russian uses one/few/many forms through `Intl.PluralRules` (`1 поле`, `2 поля`,
  `5 полей`, `21 поле`). Kyrgyz and English need no extra forms beyond English one/other.
- **Quotes:** Russian and Kyrgyz use «ёлочки».
- **Not translated:** licence and source attributions ("Contains modified Copernicus Sentinel-2
  data…", "Weather data by Open-Meteo.com…"), technical index names (NDVI, NDMI, FAO-56, RAW), and
  some sentences written by the analysis server (out-of-season reasons, provider notices, soil
  caveats, measurement hints). The analysis panel says so in Russian and Kyrgyz.
