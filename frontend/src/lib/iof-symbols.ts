// IOF control-description symbol data (pictorial symbols for columns A-H).
//
// GENERATED FILE - trimmed copy of the shared package
// ~/workspace/orienteering-map/shared/iof-description-symbols/symbols.json
// (names reduced to en + name_zh_cn, texts[] dropped). Regenerate from that
// package if the symbol data changes; do not edit by hand.
//
// Attribution (BSD 3-Clause-style terms, from the Purple Pen source headers):
//   Symbol data derived from Purple Pen by Peter Golde
//   <https://github.com/petergolde/PurplePen>, src/PurplePenCore/symbols.xml.
//   Copyright (c) 2006-2008, Peter Golde. All rights reserved.
//   Redistribution and use in source and binary forms, with or without
//   modification, are permitted provided that the copyright notice, this
//   permission notice and the following disclaimer are retained:
//   THIS SOFTWARE IS PROVIDED BY THE COPYRIGHT HOLDERS AND CONTRIBUTORS
//   "AS IS" AND ANY EXPRESS OR IMPLIED WARRANTIES ARE DISCLAIMED.
//   The name of the copyright holder may not be used to endorse or promote
//   products derived from this data without specific prior written permission.
// Full terms: shared package README.md.
//
// Coordinates: original Purple Pen box coordinates, preserved verbatim -
// box is 200 units high, centred on (0,0), x right, y UP (north = +y).
// Instructional-line symbols (kinds W/X/Y/Z/V) are 1600 units wide.

export interface IofStroke {
  type: "disc" | "circle" | "polyline" | "polygon" | "filled-polygon" | "polybezier" | "filled-polybezier";
  points: [number, number][];
  radius?: number;
  thickness?: number;
  ends?: string;
  corners?: string;
}

export interface IofSymbolEntry {
  id: string;
  kind: string;
  standard: string[] | null;
  box: { width: number; height: number };
  name_en: string;
  name_zh_cn: string;
  size_is_depth: boolean;
  strokes: IofStroke[];
}

export const IOF_SYMBOL_META = {
 "package": "iof-description-symbols",
 "version": 1,
 "source": "Purple Pen (petergolde/PurplePen, master), src/PurplePenCore/symbols.xml",
 "attribution": "Symbol data derived from Purple Pen by Peter Golde, Copyright (c) 2006-2008 Peter Golde, BSD 3-Clause-style terms (see README.md).",
 "coordinate_system": "Original Purple Pen box coordinates, preserved verbatim: box is 200 units high, centred on (0,0), x right, y UP (north = +y). Ordinary symbols are 200 wide; instructional-line symbols (kind >= 'T': V/W/X/Y/Z) are 1600 wide, x in -800..800.",
 "symbol_count": 201,
 "languages": [
  {
   "lang": "bg",
   "name": "български (България)",
   "plural-nouns": "true",
   "plural-modifiers": "true",
   "gender-modifiers": "true",
   "genders": "мъжки,женски,среден"
  },
  {
   "lang": "ca",
   "name": "Català",
   "plural-nouns": "true",
   "plural-modifiers": "true",
   "gender-modifiers": "true",
   "genders": "masculí,femení"
  },
  {
   "lang": "cs",
   "name": "čeština",
   "plural-nouns": "true",
   "plural-modifiers": "true",
   "gender-modifiers": "true",
   "genders": "maskulinum,femininum,neutrum",
   "case-modifers": "true",
   "cases": "co,čeho,čehoplur,čím,čehoplur"
  },
  {
   "lang": "de",
   "name": "Deutsch (Deutschland)",
   "plural-nouns": "true",
   "plural-modifiers": "true",
   "gender-modifiers": "true",
   "genders": "maskulin,feminin,neutrum"
  },
  {
   "lang": "en",
   "name": "English",
   "plural-nouns": "true",
   "plural-modifiers": "false",
   "gender-modifiers": "false"
  },
  {
   "lang": "en-AU",
   "name": "English (Australia)",
   "plural-nouns": "true",
   "plural-modifiers": "false",
   "gender-modifiers": "false"
  },
  {
   "lang": "en-GB",
   "name": "English (United Kingdom)",
   "plural-nouns": "true",
   "plural-modifiers": "false",
   "gender-modifiers": "false"
  },
  {
   "lang": "es",
   "name": "español",
   "plural-nouns": "true",
   "plural-modifiers": "true",
   "gender-modifiers": "true",
   "genders": "masculino,femenino"
  },
  {
   "lang": "et",
   "name": "eesti",
   "plural-nouns": "true",
   "plural-modifiers": "true",
   "gender-modifiers": "false"
  },
  {
   "lang": "fi",
   "name": "suomi",
   "plural-nouns": "true",
   "plural-modifiers": "true",
   "gender-modifiers": "false"
  },
  {
   "lang": "fr",
   "name": "Français",
   "plural-nouns": "true",
   "plural-modifiers": "true",
   "gender-modifiers": "true",
   "genders": "masculin,féminin"
  },
  {
   "lang": "hu",
   "name": "Magyar",
   "plural-nouns": "false",
   "plural-modifiers": "false",
   "gender-modifiers": "false"
  },
  {
   "lang": "it",
   "name": "Italiano",
   "plural-nouns": "true",
   "plural-modifiers": "true",
   "gender-modifiers": "true",
   "genders": "maschile,femminile"
  },
  {
   "lang": "ja",
   "name": "日本語 (日本)",
   "plural-nouns": "false",
   "plural-modifiers": "false",
   "gender-modifiers": "false"
  },
  {
   "lang": "nb-NO",
   "name": "norsk, bokmål (Norge)",
   "plural-nouns": "true",
   "plural-modifiers": "true",
   "gender-modifiers": "false"
  },
  {
   "lang": "nn-NO",
   "name": "norsk, nynorsk (Noreg)",
   "plural-nouns": "true",
   "plural-modifiers": "true",
   "gender-modifiers": "false"
  },
  {
   "lang": "pl",
   "name": "polski",
   "plural-nouns": "true",
   "plural-modifiers": "true",
   "gender-modifiers": "true",
   "genders": "męski,żeński,nijaki"
  },
  {
   "lang": "pt-BR",
   "name": "português (Brasil)",
   "plural-nouns": "true",
   "plural-modifiers": "false",
   "gender-modifiers": "true",
   "case-modifers": "false",
   "genders": "masculino,feminino"
  },
  {
   "lang": "ro",
   "name": "română",
   "plural-nouns": "false",
   "plural-modifiers": "false",
   "gender-modifiers": "false"
  },
  {
   "lang": "sk",
   "name": "slovenčina",
   "plural-nouns": "true",
   "plural-modifiers": "true",
   "gender-modifiers": "true",
   "case-modifers": "true",
   "genders": "masculine,feminine,neuter",
   "cases": "genitive,genitivePlural,instrumental,instrumentalPlural"
  },
  {
   "lang": "sv",
   "name": "Svenska",
   "plural-nouns": "true",
   "plural-modifiers": "false",
   "gender-modifiers": "false"
  },
  {
   "lang": "zh-HK",
   "name": "中文(香港特別行政區)",
   "plural-nouns": "false",
   "plural-modifiers": "false",
   "gender-modifiers": "false"
  },
  {
   "lang": "zh-TW",
   "name": "繁體中文(臺灣)",
   "plural-nouns": "true",
   "plural-modifiers": "false",
   "gender-modifiers": "false",
   "case-modifers": "false"
  }
 ],
 "note": "Trimmed copy for the web editor, generated from the full shared package (~/workspace/orienteering-map/shared/iof-description-symbols/symbols.json): names reduced to en + name_zh_cn, texts[] and replacement_id dropped. Regenerate from that package if the symbol data ever changes."
};

export const IOF_SYMBOLS: IofSymbolEntry[] = [
 {
  "id": "all_controls",
  "kind": "@",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "All controls",
  "name_zh_cn": "所有检查点",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "course_length",
  "kind": "@",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Course Length",
  "name_zh_cn": "赛程长度",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "course_length_climb",
  "kind": "@",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Course Length and Climb",
  "name_zh_cn": "赛程长度与爬高",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "number_controls",
  "kind": "@",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Number of Controls",
  "name_zh_cn": "检查点数量",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "number_points",
  "kind": "@",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Number of Points",
  "name_zh_cn": "积分值",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "basic_combo",
  "kind": "@",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "And",
  "name_zh_cn": "和",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "start",
  "kind": "A",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Start",
  "name_zh_cn": "地图起点",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polygon",
    "thickness": 12.5,
    "corners": "sharp",
    "points": [
     [
      -56,
      65
     ],
     [
      -56,
      -65
     ],
     [
      57,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "0.1N",
  "kind": "C",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Northern",
  "name_zh_cn": "北方的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      -65
     ],
     [
      0,
      65
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "corners": "sharp",
    "ends": "round",
    "points": [
     [
      -30,
      35
     ],
     [
      0,
      65
     ],
     [
      30,
      35
     ]
    ]
   }
  ]
 },
 {
  "id": "0.2NE",
  "kind": "C",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-eastern",
  "name_zh_cn": "东北方的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -55,
      -55
     ],
     [
      55,
      55
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "corners": "sharp",
    "ends": "round",
    "points": [
     [
      55,
      15
     ],
     [
      55,
      55
     ],
     [
      15,
      55
     ]
    ]
   }
  ]
 },
 {
  "id": "0.1E",
  "kind": "C",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Eastern",
  "name_zh_cn": "东方的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      0
     ],
     [
      65,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "corners": "sharp",
    "ends": "round",
    "points": [
     [
      35,
      -30
     ],
     [
      65,
      0
     ],
     [
      35,
      30
     ]
    ]
   }
  ]
 },
 {
  "id": "0.2SE",
  "kind": "C",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-eastern",
  "name_zh_cn": "东南方的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -55,
      55
     ],
     [
      55,
      -55
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "corners": "sharp",
    "ends": "round",
    "points": [
     [
      55,
      -15
     ],
     [
      55,
      -55
     ],
     [
      15,
      -55
     ]
    ]
   }
  ]
 },
 {
  "id": "0.1S",
  "kind": "C",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Southern",
  "name_zh_cn": "南方的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      -65
     ],
     [
      0,
      65
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "corners": "sharp",
    "ends": "round",
    "points": [
     [
      -30,
      -35
     ],
     [
      0,
      -65
     ],
     [
      30,
      -35
     ]
    ]
   }
  ]
 },
 {
  "id": "0.2SW",
  "kind": "C",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-western",
  "name_zh_cn": "西南方的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      55,
      55
     ],
     [
      -55,
      -55
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "corners": "sharp",
    "ends": "round",
    "points": [
     [
      -55,
      -15
     ],
     [
      -55,
      -55
     ],
     [
      -15,
      -55
     ]
    ]
   }
  ]
 },
 {
  "id": "0.1W",
  "kind": "C",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Western",
  "name_zh_cn": "西方的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      0
     ],
     [
      65,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "corners": "sharp",
    "ends": "round",
    "points": [
     [
      -35,
      -30
     ],
     [
      -65,
      0
     ],
     [
      -35,
      30
     ]
    ]
   }
  ]
 },
 {
  "id": "0.2NW",
  "kind": "C",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-western",
  "name_zh_cn": "西北方的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      55,
      -55
     ],
     [
      -55,
      55
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "corners": "sharp",
    "ends": "round",
    "points": [
     [
      -55,
      15
     ],
     [
      -55,
      55
     ],
     [
      -15,
      55
     ]
    ]
   }
  ]
 },
 {
  "id": "0.3",
  "kind": "C",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Upper",
  "name_zh_cn": "较高处的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 20,
    "points": [
     [
      0,
      40
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -60,
      40
     ],
     [
      60,
      40
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -60,
      -40
     ],
     [
      60,
      -40
     ]
    ]
   }
  ]
 },
 {
  "id": "0.4",
  "kind": "C",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Lower",
  "name_zh_cn": "较低处的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 20,
    "points": [
     [
      0,
      -40
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -60,
      40
     ],
     [
      60,
      40
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -60,
      -40
     ],
     [
      60,
      -40
     ]
    ]
   }
  ]
 },
 {
  "id": "0.5",
  "kind": "C",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Middle",
  "name_zh_cn": "中央的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 20,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -50,
      60
     ],
     [
      -50,
      -60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      50,
      60
     ],
     [
      50,
      -60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      60
     ],
     [
      0,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "1.1",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Terrace",
  "name_zh_cn": "平台",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -60,
      -70
     ],
     [
      -50,
      -30
     ],
     [
      -50,
      30
     ],
     [
      -60,
      70
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -32,
      -70
     ],
     [
      -30,
      -60
     ],
     [
      -30,
      -48
     ],
     [
      0,
      -46
     ],
     [
      30,
      -44
     ],
     [
      50,
      -47
     ],
     [
      50,
      0
     ],
     [
      50,
      47
     ],
     [
      30,
      44
     ],
     [
      0,
      46
     ],
     [
      -30,
      48
     ],
     [
      -30,
      60
     ],
     [
      -32,
      70
     ]
    ]
   }
  ]
 },
 {
  "id": "1.2",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Spur",
  "name_zh_cn": "山脊",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -70,
      -70
     ],
     [
      -60,
      -30
     ],
     [
      -60,
      30
     ],
     [
      -70,
      70
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -42,
      -70
     ],
     [
      -37,
      -42
     ],
     [
      -40,
      -23
     ],
     [
      -10,
      -21
     ],
     [
      20,
      -19
     ],
     [
      70,
      -27
     ],
     [
      70,
      0
     ],
     [
      70,
      27
     ],
     [
      20,
      19
     ],
     [
      -10,
      21
     ],
     [
      -40,
      23
     ],
     [
      -37,
      42
     ],
     [
      -42,
      70
     ]
    ]
   }
  ]
 },
 {
  "id": "1.3",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Reentrant",
  "name_zh_cn": "山谷",
  "size_is_depth": true,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -70,
      -70
     ],
     [
      -42,
      -73
     ],
     [
      -38,
      -40
     ],
     [
      -36,
      -10
     ],
     [
      -34,
      20
     ],
     [
      -27,
      70
     ],
     [
      0,
      70
     ],
     [
      27,
      70
     ],
     [
      34,
      20
     ],
     [
      36,
      -10
     ],
     [
      38,
      -40
     ],
     [
      42,
      -73
     ],
     [
      70,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "1.4",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Earth bank",
  "name_zh_cn": "土坡",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -70,
      20
     ],
     [
      -30,
      -10
     ],
     [
      30,
      -10
     ],
     [
      70,
      20
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      20,
      -5
     ],
     [
      25,
      -29
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -20,
      -5
     ],
     [
      -25,
      -29
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      55,
      9
     ],
     [
      65,
      -13
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -55,
      9
     ],
     [
      -65,
      -13
     ]
    ]
   }
  ]
 },
 {
  "id": "1.5",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Quarry",
  "name_zh_cn": "采石地",
  "size_is_depth": true,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      54,
      -60
     ],
     [
      93,
      5
     ],
     [
      52,
      64
     ],
     [
      0,
      64
     ],
     [
      -52,
      64
     ],
     [
      -93,
      5
     ],
     [
      -54,
      -60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      40,
      48
     ],
     [
      20,
      23
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -40,
      48
     ],
     [
      -20,
      23
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      66,
      -25
     ],
     [
      40,
      -17.5
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -66,
      -25
     ],
     [
      -40,
      -17.5
     ]
    ]
   }
  ]
 },
 {
  "id": "1.6",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Earth wall",
  "name_zh_cn": "土墙",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -70,
      0
     ],
     [
      70,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -48,
      17
     ],
     [
      -48,
      -17
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -16,
      -25
     ],
     [
      -16,
      25
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      16,
      -25
     ],
     [
      16,
      25
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      48,
      17
     ],
     [
      48,
      -17
     ]
    ]
   }
  ]
 },
 {
  "id": "1.7",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Erosion gully",
  "name_zh_cn": "冲沟",
  "size_is_depth": true,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      40,
      -70
     ],
     [
      0,
      70
     ],
     [
      -40,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "1.8",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Small erosion gully",
  "name_zh_cn": "小冲沟",
  "size_is_depth": true,
  "strokes": [
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -40,
      40
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -20,
      20
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      20,
      -20
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      40,
      -40
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -21,
      61
     ],
     [
      61,
      -21
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -61,
      21
     ],
     [
      21,
      -61
     ]
    ]
   }
  ]
 },
 {
  "id": "1.9",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Hill",
  "name_zh_cn": "小山",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      0,
      48.21
     ],
     [
      40.71,
      48.21
     ],
     [
      75,
      26.79
     ],
     [
      75,
      0
     ],
     [
      75,
      -26.79
     ],
     [
      40.71,
      -48.21
     ],
     [
      0,
      -48.21
     ],
     [
      -40.71,
      -48.21
     ],
     [
      -75,
      -26.79
     ],
     [
      -75,
      0
     ],
     [
      -75,
      26.79
     ],
     [
      -40.71,
      48.21
     ],
     [
      0,
      48.21
     ]
    ]
   }
  ]
 },
 {
  "id": "1.10",
  "kind": "D",
  "standard": [
   "2004"
  ],
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Knoll",
  "name_zh_cn": "小丘",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 23,
    "points": [
     [
      0,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "1.10",
  "kind": "D",
  "standard": [
   "2018"
  ],
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Knoll",
  "name_zh_cn": "小丘",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 30,
    "points": [
     [
      0,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "1.11",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Saddle",
  "name_zh_cn": "鞍部",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -40,
      -70
     ],
     [
      -10,
      -30
     ],
     [
      -10,
      30
     ],
     [
      -40,
      70
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      40,
      -70
     ],
     [
      10,
      -30
     ],
     [
      10,
      30
     ],
     [
      40,
      70
     ]
    ]
   }
  ]
 },
 {
  "id": "1.12",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Depression",
  "name_zh_cn": "洼地",
  "size_is_depth": true,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      0,
      48.21
     ],
     [
      40.71,
      48.21
     ],
     [
      75,
      26.79
     ],
     [
      75,
      0
     ],
     [
      75,
      -26.79
     ],
     [
      40.71,
      -48.21
     ],
     [
      0,
      -48.21
     ],
     [
      -40.71,
      -48.21
     ],
     [
      -75,
      -26.79
     ],
     [
      -75,
      0
     ],
     [
      -75,
      26.79
     ],
     [
      -40.71,
      48.21
     ],
     [
      0,
      48.21
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      72,
      0
     ],
     [
      30,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -72,
      0
     ],
     [
      -30,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "1.13",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Small depression",
  "name_zh_cn": "小洼地",
  "size_is_depth": true,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -50,
      50
     ],
     [
      -75,
      0
     ],
     [
      -40,
      -45
     ],
     [
      0,
      -45
     ],
     [
      40,
      -45
     ],
     [
      75,
      0
     ],
     [
      50,
      50
     ]
    ]
   }
  ]
 },
 {
  "id": "1.14",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Pit",
  "name_zh_cn": "地坑；坑洞",
  "size_is_depth": true,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -50,
      50
     ],
     [
      0,
      -50
     ],
     [
      50,
      50
     ]
    ]
   }
  ]
 },
 {
  "id": "1.15",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Broken ground",
  "name_zh_cn": "崎岖地面",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -65,
      50
     ],
     [
      -75,
      30
     ],
     [
      -61,
      13
     ],
     [
      -45,
      13
     ],
     [
      -29,
      13
     ],
     [
      -15,
      30
     ],
     [
      -25,
      50
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      65,
      50
     ],
     [
      75,
      30
     ],
     [
      61,
      13
     ],
     [
      45,
      13
     ],
     [
      29,
      13
     ],
     [
      15,
      30
     ],
     [
      25,
      50
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      20,
      -20
     ],
     [
      30,
      -40
     ],
     [
      16,
      -57
     ],
     [
      0,
      -57
     ],
     [
      -16,
      -57
     ],
     [
      -30,
      -40
     ],
     [
      -20,
      -20
     ]
    ]
   }
  ]
 },
 {
  "id": "1.16",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Ant hill (termite mound)",
  "name_zh_cn": "蚁丘",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -70,
      0
     ],
     [
      70,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      -70
     ],
     [
      0,
      70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -49.5,
      -49.5
     ],
     [
      49.5,
      49.5
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -49.5,
      49.5
     ],
     [
      49.5,
      -49.5
     ]
    ]
   }
  ]
 },
 {
  "id": "2.1",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Cliff",
  "name_zh_cn": "陡壁、峭壁",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -70,
      -20
     ],
     [
      -70,
      20
     ],
     [
      70,
      20
     ],
     [
      70,
      -20
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -23.33,
      -20
     ],
     [
      -23.33,
      15
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      23.33,
      -20
     ],
     [
      23.33,
      15
     ]
    ]
   }
  ]
 },
 {
  "id": "2.2",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Rock pillar",
  "name_zh_cn": "石柱",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "filled-polygon",
    "points": [
     [
      0,
      70
     ],
     [
      37,
      -70
     ],
     [
      -37,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "2.3",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Cave",
  "name_zh_cn": "山洞",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -25,
      70
     ],
     [
      -10.4,
      55.4
     ],
     [
      -1.4,
      35.6
     ],
     [
      0,
      15
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -25,
      -70
     ],
     [
      -10.4,
      -55.4
     ],
     [
      -1.4,
      -35.6
     ],
     [
      0,
      -15
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      50,
      30
     ],
     [
      -50,
      0
     ],
     [
      50,
      -30
     ]
    ]
   }
  ]
 },
 {
  "id": "2.4",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Boulder",
  "name_zh_cn": "石块",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "filled-polygon",
    "points": [
     [
      0,
      50
     ],
     [
      57.73,
      -50
     ],
     [
      -57.73,
      -50
     ]
    ]
   }
  ]
 },
 {
  "id": "2.5",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Boulder field",
  "name_zh_cn": "石群",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "filled-polygon",
    "points": [
     [
      -72,
      -72
     ],
     [
      -44.25,
      -24
     ],
     [
      -16.5,
      -72
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      72,
      -72
     ],
     [
      44.25,
      -24
     ],
     [
      16.5,
      -72
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      -72,
      24
     ],
     [
      -44.25,
      72
     ],
     [
      -16.5,
      24
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      72,
      24
     ],
     [
      44.25,
      72
     ],
     [
      16.5,
      24
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      -27.75,
      -24
     ],
     [
      0,
      24
     ],
     [
      27.75,
      -24
     ]
    ]
   }
  ]
 },
 {
  "id": "2.6",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Boulder cluster",
  "name_zh_cn": "石堆",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "filled-polygon",
    "points": [
     [
      25.1,
      30
     ],
     [
      69.3,
      -50
     ],
     [
      -25.1,
      -50
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      -25.1,
      50
     ],
     [
      25.1,
      -30
     ],
     [
      -69.3,
      -30
     ]
    ]
   }
  ]
 },
 {
  "id": "2.7",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Stony ground",
  "name_zh_cn": "碎石地",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -60,
      -60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -60,
      -30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -60,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -60,
      30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -60,
      60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -30,
      -60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -30,
      -30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -30,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -30,
      30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -30,
      60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      -60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      -30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      30,
      -60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      30,
      -30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      30,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      30,
      30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      30,
      60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      60,
      -60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      60,
      -30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      60,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      60,
      30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      60,
      60
     ]
    ]
   }
  ]
 },
 {
  "id": "2.8",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Bare rock",
  "name_zh_cn": "裸岩地",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -70,
      0
     ],
     [
      -25,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      -70
     ],
     [
      0,
      -25
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      70,
      0
     ],
     [
      25,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      70
     ],
     [
      0,
      25
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -49.5,
      -49.5
     ],
     [
      -17.68,
      -17.68
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -49.5,
      49.5
     ],
     [
      -17.68,
      17.68
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      49.5,
      -49.5
     ],
     [
      17.68,
      -17.68
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      49.5,
      49.5
     ],
     [
      17.68,
      17.68
     ]
    ]
   }
  ]
 },
 {
  "id": "2.9",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Narrow passage",
  "name_zh_cn": "狭窄通道",
  "size_is_depth": true,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -45,
      -70
     ],
     [
      -20,
      -70
     ],
     [
      -20,
      70
     ],
     [
      -45,
      70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      45,
      -70
     ],
     [
      20,
      -70
     ],
     [
      20,
      70
     ],
     [
      45,
      70
     ]
    ]
   }
  ]
 },
 {
  "id": "2.10",
  "kind": "D",
  "standard": [
   "2018"
  ],
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Trench",
  "name_zh_cn": "壕沟",
  "size_is_depth": true,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      50
     ],
     [
      -35,
      50
     ],
     [
      -35,
      -50
     ],
     [
      35,
      -50
     ],
     [
      35,
      50
     ],
     [
      65,
      50
     ]
    ]
   }
  ]
 },
 {
  "id": "3.1",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Lake",
  "name_zh_cn": "湖泊",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 10,
    "ends": "round",
    "points": [
     [
      -39,
      -10
     ],
     [
      -39,
      -5
     ],
     [
      -39,
      -5
     ],
     [
      -39,
      0
     ],
     [
      -39,
      20
     ],
     [
      -13,
      20
     ],
     [
      -13,
      0
     ],
     [
      -13,
      -20
     ],
     [
      13,
      -20
     ],
     [
      13,
      0
     ],
     [
      13,
      20
     ],
     [
      39,
      20
     ],
     [
      39,
      0
     ],
     [
      39,
      -5
     ],
     [
      39,
      -5
     ],
     [
      39,
      -10
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      0,
      48.21
     ],
     [
      40.71,
      48.21
     ],
     [
      75,
      26.79
     ],
     [
      75,
      0
     ],
     [
      75,
      -26.79
     ],
     [
      40.71,
      -48.21
     ],
     [
      0,
      -48.21
     ],
     [
      -40.71,
      -48.21
     ],
     [
      -75,
      -26.79
     ],
     [
      -75,
      0
     ],
     [
      -75,
      26.79
     ],
     [
      -40.71,
      48.21
     ],
     [
      0,
      48.21
     ]
    ]
   }
  ]
 },
 {
  "id": "3.2",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Pond",
  "name_zh_cn": "池塘",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 10,
    "ends": "round",
    "points": [
     [
      -65,
      45
     ],
     [
      -65,
      50
     ],
     [
      -65,
      50
     ],
     [
      -65,
      55
     ],
     [
      -65,
      75
     ],
     [
      -39,
      75
     ],
     [
      -39,
      55
     ],
     [
      -39,
      35
     ],
     [
      -13,
      35
     ],
     [
      -13,
      55
     ],
     [
      -13,
      75
     ],
     [
      13,
      75
     ],
     [
      13,
      55
     ],
     [
      13,
      35
     ],
     [
      39,
      35
     ],
     [
      39,
      55
     ],
     [
      39,
      75
     ],
     [
      65,
      75
     ],
     [
      65,
      55
     ],
     [
      65,
      50
     ],
     [
      65,
      50
     ],
     [
      65,
      45
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -40,
      10
     ],
     [
      -60,
      -30
     ],
     [
      -32,
      -66
     ],
     [
      0,
      -66
     ],
     [
      32,
      -66
     ],
     [
      60,
      -30
     ],
     [
      40,
      10
     ]
    ]
   }
  ]
 },
 {
  "id": "3.3",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Water hole",
  "name_zh_cn": "水坑",
  "size_is_depth": true,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 10,
    "ends": "round",
    "points": [
     [
      -65,
      45
     ],
     [
      -65,
      50
     ],
     [
      -65,
      50
     ],
     [
      -65,
      55
     ],
     [
      -65,
      75
     ],
     [
      -39,
      75
     ],
     [
      -39,
      55
     ],
     [
      -39,
      35
     ],
     [
      -13,
      35
     ],
     [
      -13,
      55
     ],
     [
      -13,
      75
     ],
     [
      13,
      75
     ],
     [
      13,
      55
     ],
     [
      13,
      35
     ],
     [
      39,
      35
     ],
     [
      39,
      55
     ],
     [
      39,
      75
     ],
     [
      65,
      75
     ],
     [
      65,
      55
     ],
     [
      65,
      50
     ],
     [
      65,
      50
     ],
     [
      65,
      45
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -40,
      10
     ],
     [
      0,
      -70
     ],
     [
      40,
      10
     ]
    ]
   }
  ]
 },
 {
  "id": "3.4",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "River, stream, water course",
  "name_zh_cn": "河川、溪流、水道",
  "size_is_depth": true,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -60,
      80
     ],
     [
      -65,
      75
     ],
     [
      -65,
      75
     ],
     [
      -70,
      70
     ],
     [
      -90,
      50
     ],
     [
      -70,
      30
     ],
     [
      -50,
      50
     ],
     [
      -30,
      70
     ],
     [
      -10,
      50
     ],
     [
      -30,
      30
     ],
     [
      -50,
      10
     ],
     [
      -30,
      -10
     ],
     [
      -10,
      10
     ],
     [
      10,
      30
     ],
     [
      30,
      10
     ],
     [
      10,
      -10
     ],
     [
      -10,
      -30
     ],
     [
      10,
      -50
     ],
     [
      30,
      -30
     ],
     [
      50,
      -10
     ],
     [
      70,
      -30
     ],
     [
      50,
      -50
     ],
     [
      30,
      -70
     ],
     [
      50,
      -90
     ],
     [
      70,
      -70
     ],
     [
      75,
      -65
     ],
     [
      75,
      -65
     ],
     [
      80,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "3.5",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Minor water channel, ditch",
  "name_zh_cn": "小水道；沟渠",
  "size_is_depth": true,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 10,
    "ends": "round",
    "points": [
     [
      -48,
      64
     ],
     [
      -52,
      60
     ],
     [
      -52,
      60
     ],
     [
      -56,
      56
     ],
     [
      -72,
      40
     ],
     [
      -56,
      24
     ],
     [
      -40,
      40
     ],
     [
      -24,
      56
     ],
     [
      -8,
      40
     ],
     [
      -24,
      24
     ],
     [
      -40,
      8
     ],
     [
      -24,
      -8
     ],
     [
      -8,
      8
     ],
     [
      8,
      24
     ],
     [
      24,
      8
     ],
     [
      8,
      -8
     ],
     [
      -8,
      -24
     ],
     [
      8,
      -40
     ],
     [
      24,
      -24
     ],
     [
      40,
      -8
     ],
     [
      56,
      -24
     ],
     [
      40,
      -40
     ],
     [
      24,
      -56
     ],
     [
      40,
      -72
     ],
     [
      56,
      -56
     ],
     [
      60,
      -52
     ],
     [
      60,
      -52
     ],
     [
      64,
      -48
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -32,
      80
     ],
     [
      -5,
      53
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      10,
      38
     ],
     [
      38,
      10
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      53,
      -5
     ],
     [
      80,
      -32
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -80,
      32
     ],
     [
      -53,
      5
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -38,
      -10
     ],
     [
      -10,
      -38
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      5,
      -53
     ],
     [
      32,
      -80
     ]
    ]
   }
  ]
 },
 {
  "id": "3.6",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Narrow marsh",
  "name_zh_cn": "狭窄沼泽",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -50,
      50
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -25,
      25
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      25,
      -25
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      50,
      -50
     ]
    ]
   }
  ]
 },
 {
  "id": "3.7",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Marsh",
  "name_zh_cn": "沼泽",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -64,
      0
     ],
     [
      64,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -48,
      32
     ],
     [
      48,
      32
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -48,
      -32
     ],
     [
      48,
      -32
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -32,
      64
     ],
     [
      32,
      64
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -32,
      -64
     ],
     [
      32,
      -64
     ]
    ]
   }
  ]
 },
 {
  "id": "3.8",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Firm ground in marsh",
  "name_zh_cn": "沼泽中干地",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "filled-polygon",
    "points": [
     [
      70,
      70
     ],
     [
      70,
      57.5
     ],
     [
      -70,
      57.5
     ],
     [
      -70,
      70
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      70,
      38.125
     ],
     [
      70,
      25.625
     ],
     [
      36.991,
      25.625
     ],
     [
      31.765,
      31.875
     ],
     [
      23.906,
      38.125
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      -70,
      38.125
     ],
     [
      -70,
      25.625
     ],
     [
      -36.991,
      25.625
     ],
     [
      -31.765,
      31.875
     ],
     [
      -23.906,
      38.125
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      -70,
      6.25
     ],
     [
      -70,
      -6.25
     ],
     [
      -44.564,
      -6.25
     ],
     [
      -45,
      0
     ],
     [
      -44.564,
      6.25
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      70,
      6.25
     ],
     [
      70,
      -6.25
     ],
     [
      44.564,
      -6.25
     ],
     [
      45,
      0
     ],
     [
      44.564,
      6.25
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      70,
      -38.125
     ],
     [
      70,
      -25.625
     ],
     [
      36.991,
      -25.625
     ],
     [
      31.765,
      -31.875
     ],
     [
      23.906,
      -38.125
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      -70,
      -38.125
     ],
     [
      -70,
      -25.625
     ],
     [
      -36.991,
      -25.625
     ],
     [
      -31.765,
      -31.875
     ],
     [
      -23.906,
      -38.125
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      70,
      -70
     ],
     [
      70,
      -57.5
     ],
     [
      -70,
      -57.5
     ],
     [
      -70,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "3.9",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Well",
  "name_zh_cn": "水井",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 10,
    "ends": "round",
    "points": [
     [
      -39,
      -60
     ],
     [
      -39,
      -55
     ],
     [
      -39,
      -55
     ],
     [
      -39,
      -50
     ],
     [
      -39,
      -30
     ],
     [
      -13,
      -30
     ],
     [
      -13,
      -50
     ],
     [
      -13,
      -70
     ],
     [
      13,
      -70
     ],
     [
      13,
      -50
     ],
     [
      13,
      -30
     ],
     [
      39,
      -30
     ],
     [
      39,
      -50
     ],
     [
      39,
      -55
     ],
     [
      39,
      -55
     ],
     [
      39,
      -60
     ]
    ]
   },
   {
    "type": "circle",
    "thickness": 12.5,
    "radius": 44,
    "points": [
     [
      0,
      25
     ]
    ]
   }
  ]
 },
 {
  "id": "3.10",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Spring",
  "name_zh_cn": "泉源",
  "size_is_depth": true,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -35,
      35
     ],
     [
      -28,
      26
     ],
     [
      -10,
      5
     ],
     [
      1,
      7
     ],
     [
      26,
      10
     ],
     [
      40,
      0
     ],
     [
      20,
      -20
     ],
     [
      0,
      -40
     ],
     [
      20,
      -60
     ],
     [
      40,
      -40
     ],
     [
      60,
      -20
     ],
     [
      80,
      -40
     ],
     [
      60,
      -60
     ],
     [
      55,
      -66
     ],
     [
      55,
      -69
     ],
     [
      55,
      -75
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -10,
      50
     ],
     [
      -40,
      103
     ],
     [
      -103,
      40
     ],
     [
      -50,
      10
     ]
    ]
   }
  ]
 },
 {
  "id": "3.11",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Water tank, trough",
  "name_zh_cn": "水箱",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 10,
    "ends": "round",
    "points": [
     [
      -65,
      45
     ],
     [
      -65,
      50
     ],
     [
      -65,
      50
     ],
     [
      -65,
      55
     ],
     [
      -65,
      75
     ],
     [
      -39,
      75
     ],
     [
      -39,
      55
     ],
     [
      -39,
      35
     ],
     [
      -13,
      35
     ],
     [
      -13,
      55
     ],
     [
      -13,
      75
     ],
     [
      13,
      75
     ],
     [
      13,
      55
     ],
     [
      13,
      35
     ],
     [
      39,
      35
     ],
     [
      39,
      55
     ],
     [
      39,
      75
     ],
     [
      65,
      75
     ],
     [
      65,
      55
     ],
     [
      65,
      50
     ],
     [
      65,
      50
     ],
     [
      65,
      45
     ]
    ]
   },
   {
    "type": "polygon",
    "thickness": 12.5,
    "corners": "round",
    "points": [
     [
      -50,
      10
     ],
     [
      -50,
      -50
     ],
     [
      50,
      -50
     ],
     [
      50,
      10
     ]
    ]
   }
  ]
 },
 {
  "id": "4.1",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Open land",
  "name_zh_cn": "空旷地",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polygon",
    "thickness": 12.5,
    "corners": "round",
    "points": [
     [
      0,
      66
     ],
     [
      66,
      0
     ],
     [
      0,
      -66
     ],
     [
      -66,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "4.2",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Semi-open land",
  "name_zh_cn": "有零散树木的空旷地",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      66
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      22,
      44
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      44,
      22
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      66,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      44,
      -22
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      22,
      -44
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      -66
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -22,
      -44
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -44,
      -22
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -66,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -44,
      22
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -22,
      44
     ]
    ]
   }
  ]
 },
 {
  "id": "4.3",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Forest corner",
  "name_zh_cn": "树林之角",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polygon",
    "thickness": 12.5,
    "corners": "round",
    "points": [
     [
      0,
      0
     ],
     [
      0,
      66
     ],
     [
      -66,
      0
     ],
     [
      0,
      -66
     ],
     [
      66,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "4.4",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Clearing",
  "name_zh_cn": "林中空地",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      66
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      33,
      57.16
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      57.16,
      33
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      66,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      57.16,
      -33
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      33,
      -57.16
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      -66
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -33,
      -57.16
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -57.16,
      -33
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -66,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -57.16,
      33
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -33,
      57.16
     ]
    ]
   }
  ]
 },
 {
  "id": "4.5",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Thicket",
  "name_zh_cn": "浓密植被",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      21,
      71
     ],
     [
      -71,
      -21
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      47,
      47
     ],
     [
      -47,
      -47
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      71,
      21
     ],
     [
      -21,
      -71
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -21,
      71
     ],
     [
      71,
      -21
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -47,
      47
     ],
     [
      47,
      -47
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -71,
      21
     ],
     [
      21,
      -71
     ]
    ]
   }
  ]
 },
 {
  "id": "4.6",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Hedge, Linear thicket",
  "name_zh_cn": "线性浓密植被",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 17.5,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "circle",
    "thickness": 10,
    "radius": 17.5,
    "points": [
     [
      47.5,
      47.5
     ]
    ]
   },
   {
    "type": "circle",
    "thickness": 10,
    "radius": 17.5,
    "points": [
     [
      -47.5,
      -47.5
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -75,
      -75
     ],
     [
      -63,
      -63
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      75,
      75
     ],
     [
      63,
      63
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "flat",
    "corners": "round",
    "points": [
     [
      35,
      35
     ],
     [
      12,
      12
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "flat",
    "corners": "round",
    "points": [
     [
      -35,
      -35
     ],
     [
      -12,
      -12
     ]
    ]
   }
  ]
 },
 {
  "id": "4.7",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Vegetation boundary",
  "name_zh_cn": "植被分界",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -50,
      60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -25,
      45
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      25,
      15
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      50,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      25,
      -15
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      -30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -25,
      -45
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -50,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "4.8",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Copse",
  "name_zh_cn": "小片树林",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -23,
      -40
     ],
     [
      -23,
      -70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      23,
      -40
     ],
     [
      23,
      -70
     ]
    ]
   },
   {
    "type": "polygon",
    "thickness": 12.5,
    "corners": "round",
    "points": [
     [
      -60,
      -35
     ],
     [
      -23,
      70
     ],
     [
      0,
      4.73
     ],
     [
      23,
      70
     ],
     [
      60,
      -35
     ]
    ]
   }
  ]
 },
 {
  "id": "4.9",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Distinctive tree",
  "name_zh_cn": "明显的树",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      -40
     ],
     [
      0,
      -70
     ]
    ]
   },
   {
    "type": "polygon",
    "thickness": 12.5,
    "corners": "round",
    "points": [
     [
      0,
      70
     ],
     [
      -37,
      -35
     ],
     [
      37,
      -35
     ]
    ]
   }
  ]
 },
 {
  "id": "4.10",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Tree stump, Root stock",
  "name_zh_cn": "树桩；树根",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 12.5,
    "radius": 60,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "flat",
    "corners": "round",
    "points": [
     [
      42,
      42
     ],
     [
      -42,
      -42
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "flat",
    "corners": "round",
    "points": [
     [
      42,
      -42
     ],
     [
      -42,
      42
     ]
    ]
   }
  ]
 },
 {
  "id": "5.1",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Road",
  "name_zh_cn": "大路",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 15,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -73,
      -73
     ],
     [
      73,
      73
     ]
    ]
   }
  ]
 },
 {
  "id": "5.2",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Track, Path",
  "name_zh_cn": "小径",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -75,
      -75
     ],
     [
      -39,
      -39
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      18,
      18
     ],
     [
      -18,
      -18
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      75,
      75
     ],
     [
      39,
      39
     ]
    ]
   }
  ]
 },
 {
  "id": "5.3",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Ride",
  "name_zh_cn": "林中间隙",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      48,
      72
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      24,
      48
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      24
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -24,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -48,
      -24
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -72,
      -48
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      72,
      48
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      48,
      24
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      24,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      0,
      -24
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -24,
      -48
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -48,
      -72
     ]
    ]
   }
  ]
 },
 {
  "id": "5.4",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Bridge",
  "name_zh_cn": "桥",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      20,
      70
     ],
     [
      20,
      40
     ],
     [
      -40,
      -20
     ],
     [
      -70,
      -20
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      70,
      20
     ],
     [
      40,
      20
     ],
     [
      -20,
      -40
     ],
     [
      -20,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "5.5",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Power line",
  "name_zh_cn": "电缆线",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -75,
      -75
     ],
     [
      75,
      75
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      17.5,
      57.5
     ],
     [
      57.5,
      17.5
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -17.5,
      -57.5
     ],
     [
      -57.5,
      -17.5
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -20,
      20
     ],
     [
      20,
      -20
     ]
    ]
   }
  ]
 },
 {
  "id": "5.6",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Power line pylon",
  "name_zh_cn": "电缆线支架",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 40,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -75,
      -75
     ],
     [
      75,
      75
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      25,
      55
     ],
     [
      55,
      25
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -25,
      -55
     ],
     [
      -55,
      -25
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -15,
      15
     ],
     [
      15,
      -15
     ]
    ]
   }
  ]
 },
 {
  "id": "5.7",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Tunnel",
  "name_zh_cn": "隧道",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      -30
     ],
     [
      65,
      -30
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      30
     ],
     [
      65,
      30
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -25,
      65
     ],
     [
      0,
      30
     ],
     [
      25,
      65
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -25,
      -65
     ],
     [
      0,
      -30
     ],
     [
      25,
      -65
     ]
    ]
   }
  ]
 },
 {
  "id": "5.8",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Stone wall",
  "name_zh_cn": "石墙",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 20,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 20,
    "points": [
     [
      45,
      45
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 20,
    "points": [
     [
      -45,
      -45
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -75,
      -75
     ],
     [
      75,
      75
     ]
    ]
   }
  ]
 },
 {
  "id": "5.9",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Fence",
  "name_zh_cn": "围栏",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      50,
      70
     ],
     [
      -50,
      -30
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      50,
      70
     ],
     [
      50,
      30
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      16.67,
      36.67
     ],
     [
      16.67,
      -3.33
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -16.67,
      3.33
     ],
     [
      -16.67,
      -36.67
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -50,
      -30
     ],
     [
      -50,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "5.10",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Crossing point",
  "name_zh_cn": "穿越点",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      0
     ],
     [
      -20,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      65,
      0
     ],
     [
      20,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -20,
      70
     ],
     [
      -20,
      -70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      20,
      70
     ],
     [
      20,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "5.11",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Building",
  "name_zh_cn": "建筑物",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "filled-polygon",
    "points": [
     [
      -50,
      -50
     ],
     [
      -50,
      50
     ],
     [
      50,
      50
     ],
     [
      50,
      -50
     ]
    ]
   }
  ]
 },
 {
  "id": "5.12",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Paved area",
  "name_zh_cn": "人工铺砌地面",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -12,
      60
     ],
     [
      -60,
      12
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      36,
      60
     ],
     [
      -60,
      -36
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -36,
      -60
     ],
     [
      60,
      36
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      12,
      -60
     ],
     [
      60,
      -12
     ]
    ]
   },
   {
    "type": "polygon",
    "thickness": 12.5,
    "corners": "round",
    "points": [
     [
      -60,
      -60
     ],
     [
      -60,
      60
     ],
     [
      60,
      60
     ],
     [
      60,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "5.13",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Ruin",
  "name_zh_cn": "废屋",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -60,
      15
     ],
     [
      -60,
      60
     ],
     [
      -15,
      60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -60,
      -15
     ],
     [
      -60,
      -60
     ],
     [
      -15,
      -60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      60,
      15
     ],
     [
      60,
      60
     ],
     [
      15,
      60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      60,
      -15
     ],
     [
      60,
      -60
     ],
     [
      15,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "5.14",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Pipeline",
  "name_zh_cn": "管道; 雪车滑道或冰橇赛道",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      70,
      70
     ],
     [
      -57.5,
      -57.5
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -70,
      -30
     ],
     [
      -30,
      -30
     ],
     [
      -30,
      -70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -30,
      10
     ],
     [
      10,
      10
     ],
     [
      10,
      -30
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      10,
      50
     ],
     [
      50,
      50
     ],
     [
      50,
      10
     ]
    ]
   }
  ]
 },
 {
  "id": "5.15",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Tower",
  "name_zh_cn": "塔架或铁塔",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -50,
      60
     ],
     [
      50,
      60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      60
     ],
     [
      0,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "5.16",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Shooting platform",
  "name_zh_cn": "射击台",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      30,
      60
     ],
     [
      -30,
      60
     ],
     [
      -30,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "5.17",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Boundary stone, Cairn",
  "name_zh_cn": "界石；石标志",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 12.5,
    "radius": 60,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 20,
    "points": [
     [
      0,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "5.18",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Fodder rack",
  "name_zh_cn": "饲料箱",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      -65
     ],
     [
      0,
      65
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -30,
      35
     ],
     [
      0,
      65
     ],
     [
      30,
      35
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -30,
      -65
     ],
     [
      30,
      -65
     ]
    ]
   }
  ]
 },
 {
  "id": "5.19",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Charcoal burning ground",
  "name_zh_cn": "炭灰地；斜坡平台",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 12.5,
    "radius": 68,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "polygon",
    "thickness": 10,
    "corners": "round",
    "points": [
     [
      0,
      68
     ],
     [
      58.9,
      -34
     ],
     [
      -58.9,
      -34
     ]
    ]
   }
  ]
 },
 {
  "id": "5.20",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Monument or statue",
  "name_zh_cn": "纪念碑或雕像",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -55,
      -60
     ],
     [
      55,
      -60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -35,
      -60
     ],
     [
      0,
      60
     ],
     [
      35,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "5.23",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Building pass-through",
  "name_zh_cn": "可穿越建筑物的通道",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -60,
      60
     ],
     [
      60,
      60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -40,
      60
     ],
     [
      -40,
      -60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      40,
      60
     ],
     [
      40,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "5.24",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Stairway",
  "name_zh_cn": "阶梯",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -70,
      -45
     ],
     [
      -35,
      -45
     ],
     [
      -35,
      -15
     ],
     [
      0,
      -15
     ],
     [
      0,
      15
     ],
     [
      35,
      15
     ],
     [
      35,
      45
     ],
     [
      70,
      45
     ]
    ]
   }
  ]
 },
 {
  "id": "5.25",
  "kind": "D",
  "standard": [
   "2018"
  ],
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Flower bed / Out of bounds area",
  "name_zh_cn": "花坛；禁区",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 10,
    "ends": "round",
    "points": [
     [
      0,
      -37
     ],
     [
      -7.660444,
      -43.42788
     ],
     [
      -19.01736,
      -53.69468
     ],
     [
      -31.15262,
      -44.8779
     ],
     [
      -43.28787,
      -36.06112
     ],
     [
      -37.03304,
      -22.08743
     ],
     [
      -33.28698,
      -12.81559
     ],
     [
      -41.76746,
      -7.516402
     ],
     [
      -55.04125,
      0.1120522
     ],
     [
      -50.40599,
      14.3779
     ],
     [
      -45.77074,
      28.64375
     ],
     [
      -30.54812,
      27.01316
     ],
     [
      -20.57248,
      26.3156
     ],
     [
      -18.15326,
      36.01855
     ],
     [
      -15,
      51
     ],
     [
      9.301504e-07,
      51
     ],
     [
      15,
      51
     ],
     [
      18.15326,
      36.01855
     ],
     [
      20.57248,
      26.3156
     ],
     [
      30.54812,
      27.01316
     ],
     [
      45.77074,
      28.64375
     ],
     [
      50.40599,
      14.3779
     ],
     [
      55.04125,
      0.1120543
     ],
     [
      41.76746,
      -7.516402
     ],
     [
      33.28698,
      -12.81559
     ],
     [
      37.03304,
      -22.08743
     ],
     [
      43.28787,
      -36.06112
     ],
     [
      31.15262,
      -44.8779
     ],
     [
      19.01736,
      -53.69468
     ],
     [
      7.660444,
      -43.42788
     ],
     [
      0,
      -37
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      -2
     ]
    ]
   },
   {
    "type": "polygon",
    "thickness": 12.5,
    "corners": "round",
    "points": [
     [
      -70,
      -70
     ],
     [
      -70,
      70
     ],
     [
      70,
      70
     ],
     [
      70,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "5.26",
  "kind": "D",
  "standard": [
   "2018"
  ],
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Railway",
  "name_zh_cn": "铁路",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -44.97,
      -67.76
     ],
     [
      74.54,
      32.52
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -74.54,
      -32.52
     ],
     [
      44.97,
      67.76
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      14.47,
      -37.47
     ],
     [
      -34.38,
      20.75
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -5.45,
      -54.18
     ],
     [
      -54.3,
      4.04
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -25.37,
      -70.89
     ],
     [
      -74.22,
      -12.67
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      34.38,
      -20.75
     ],
     [
      -14.47,
      37.47
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      54.3,
      -4.04
     ],
     [
      5.45,
      54.18
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      74.22,
      12.67
     ],
     [
      25.37,
      70.89
     ]
    ]
   }
  ]
 },
 {
  "id": "6.1",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Special item",
  "name_zh_cn": "明显的特征；特定的项目",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      45,
      45
     ],
     [
      -45,
      -45
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -45,
      45
     ],
     [
      45,
      -45
     ]
    ]
   }
  ]
 },
 {
  "id": "6.2",
  "kind": "D",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Special item",
  "name_zh_cn": "明显的特征；特定的项目",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 12.5,
    "radius": 55,
    "points": [
     [
      0,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "8.1",
  "kind": "E",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Low",
  "name_zh_cn": "低矮的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -70,
      -10
     ],
     [
      -30,
      20
     ],
     [
      30,
      20
     ],
     [
      70,
      -10
     ]
    ]
   }
  ]
 },
 {
  "id": "8.2",
  "kind": "E",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Shallow",
  "name_zh_cn": "浅的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -70,
      10
     ],
     [
      -30,
      -20
     ],
     [
      30,
      -20
     ],
     [
      70,
      10
     ]
    ]
   }
  ]
 },
 {
  "id": "8.3",
  "kind": "E",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Deep",
  "name_zh_cn": "深的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -70,
      70
     ],
     [
      -35,
      72
     ],
     [
      -30,
      50
     ],
     [
      -30,
      10
     ],
     [
      -30,
      -30
     ],
     [
      -30,
      -70
     ],
     [
      0,
      -70
     ],
     [
      30,
      -70
     ],
     [
      30,
      -30
     ],
     [
      30,
      10
     ],
     [
      30,
      50
     ],
     [
      35,
      72
     ],
     [
      70,
      70
     ]
    ]
   }
  ]
 },
 {
  "id": "8.4",
  "kind": "E",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Overgrown",
  "name_zh_cn": "杂草丛生的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      42,
      64
     ],
     [
      42,
      -64
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      14,
      64
     ],
     [
      14,
      -64
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -14,
      64
     ],
     [
      -14,
      -64
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -42,
      64
     ],
     [
      -42,
      -64
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      64,
      42
     ],
     [
      -64,
      42
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      64,
      14
     ],
     [
      -64,
      14
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      64,
      -14
     ],
     [
      -64,
      -14
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      64,
      -42
     ],
     [
      -64,
      -42
     ]
    ]
   }
  ]
 },
 {
  "id": "8.5",
  "kind": "E",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Open",
  "name_zh_cn": "空旷的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -60,
      60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -20,
      60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      20,
      60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      60,
      60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -60,
      20
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -60,
      -20
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -60,
      -60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      -20,
      -60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      20,
      -60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      60,
      -60
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      60,
      -20
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 7.5,
    "points": [
     [
      60,
      20
     ]
    ]
   }
  ]
 },
 {
  "id": "8.6",
  "kind": "E",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Rocky, stony",
  "name_zh_cn": "岩石的、多石的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "filled-polygon",
    "points": [
     [
      -72,
      0
     ],
     [
      -44.25,
      48
     ],
     [
      -16.5,
      0
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      72,
      0
     ],
     [
      44.25,
      48
     ],
     [
      16.5,
      0
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      -27.75,
      -48
     ],
     [
      0,
      0
     ],
     [
      27.75,
      -48
     ]
    ]
   }
  ]
 },
 {
  "id": "8.7",
  "kind": "E",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Marshy",
  "name_zh_cn": "沼泽化的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      30,
      35
     ],
     [
      -30,
      35
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      30,
      0
     ],
     [
      -30,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      30,
      -35
     ],
     [
      -30,
      -35
     ]
    ]
   }
  ]
 },
 {
  "id": "8.8",
  "kind": "E",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Sandy",
  "name_zh_cn": "多沙的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -15,
      -31
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      48,
      2
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -70,
      -31
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      17,
      -46
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -34,
      13
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -24,
      30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      28,
      44
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -4,
      26
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      47,
      -45
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      38,
      19
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      33,
      -64
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      62,
      41
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -64,
      20
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -65,
      62
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      56,
      -25
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      69,
      -67
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -41,
      42
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -70,
      -65
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      20,
      -7
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -39,
      -65
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      56,
      63
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -52,
      -48
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -34,
      -6
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -6,
      65
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -21,
      -69
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      67,
      -49
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -51,
      -30
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -2,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -61,
      -8
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      19,
      69
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      6,
      46
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      0,
      -56
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      6,
      -25
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -25,
      -50
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      19,
      28
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      69,
      -12
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      66,
      19
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -66,
      38
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -24,
      65
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      35,
      -21
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -33,
      -33
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      51,
      -63
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      38,
      67
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      14,
      -70
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -44,
      66
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      13,
      10
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -14,
      47
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -17,
      -12
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -16,
      12
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 5,
    "points": [
     [
      -51,
      7
     ]
    ]
   }
  ]
 },
 {
  "id": "8.9",
  "kind": "E",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Needle-leaved",
  "name_zh_cn": "针叶的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -17,
      10
     ],
     [
      -40,
      -35
     ],
     [
      40,
      -35
     ],
     [
      17,
      10
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      -40
     ],
     [
      0,
      -70
     ]
    ]
   },
   {
    "type": "polygon",
    "thickness": 12.5,
    "corners": "round",
    "points": [
     [
      0,
      70
     ],
     [
      -35,
      15
     ],
     [
      35,
      15
     ]
    ]
   }
  ]
 },
 {
  "id": "8.10",
  "kind": "E",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Broad-leaved",
  "name_zh_cn": "阔叶的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      0,
      -20
     ],
     [
      15,
      -70
     ],
     [
      71.45,
      -28.99
     ],
     [
      28.53,
      0.73
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      28.53,
      0.73
     ],
     [
      80.72,
      -0.46
     ],
     [
      59.16,
      65.9
     ],
     [
      17.63,
      34.27
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      17.63,
      34.27
     ],
     [
      34.89,
      83.54
     ],
     [
      -34.89,
      83.54
     ],
     [
      -17.63,
      34.27
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -17.63,
      34.27
     ],
     [
      -59.16,
      65.9
     ],
     [
      -80.72,
      -0.46
     ],
     [
      -28.53,
      0.73
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -28.53,
      0.73
     ],
     [
      -71.45,
      -28.99
     ],
     [
      -15,
      -70
     ],
     [
      0,
      -20
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      0,
      -20
     ],
     [
      0,
      -40
     ],
     [
      0,
      -60
     ],
     [
      7,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "8.11",
  "kind": "E",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Ruined",
  "name_zh_cn": "倒塌毁坏的",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -60,
      -60
     ],
     [
      -58,
      8
     ],
     [
      -67,
      44
     ],
     [
      -45,
      58
     ],
     [
      -25,
      70
     ],
     [
      18,
      20
     ],
     [
      60,
      -30
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      20,
      -30
     ],
     [
      60,
      -30
     ],
     [
      60,
      10
     ]
    ]
   }
  ]
 },
 {
  "id": "10.1",
  "kind": "F",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Crossing",
  "name_zh_cn": "交会处",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      70,
      70
     ],
     [
      -70,
      -70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -70,
      70
     ],
     [
      70,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "10.1single",
  "kind": "F",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Crossing (objects of same kind)",
  "name_zh_cn": "交会处 (相同特征)",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "10.2",
  "kind": "F",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Junction",
  "name_zh_cn": "连接处",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      55,
      70
     ],
     [
      -55,
      -70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -55,
      70
     ],
     [
      0,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "10.2single",
  "kind": "F",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Junction (objects of same kind)",
  "name_zh_cn": "连接处 (相同特征)",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "11.7",
  "kind": "F",
  "standard": [
   "2018"
  ],
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Bend",
  "name_zh_cn": "转弯处",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      35,
      70
     ],
     [
      25,
      62.22
     ],
     [
      -15,
      31.11
     ],
     [
      -25,
      23.33
     ],
     [
      -45,
      7.78
     ],
     [
      -45,
      -7.78
     ],
     [
      -25,
      -23.33
     ],
     [
      -15,
      -31.11
     ],
     [
      25,
      -62.22
     ],
     [
      35,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "9.1high",
  "kind": "F",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Height of feature",
  "name_zh_cn": "特征物距离地面的高度",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "9.1deep",
  "kind": "F",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Depth of feature",
  "name_zh_cn": "特征物距离地面的深度",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "9.2",
  "kind": "F",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Size of feature",
  "name_zh_cn": "特征物在水平面上的尺寸",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "9.3high",
  "kind": "F",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Height of feature on slope",
  "name_zh_cn": "斜坡上特征物的高度",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "9.3deep",
  "kind": "F",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Depth of feature on slope",
  "name_zh_cn": "斜坡上特征物的深度",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "9.4",
  "kind": "F",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Size of two features",
  "name_zh_cn": "两个特征物的高度",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "11.1N",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North side",
  "name_zh_cn": "北面外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      0,
      -20
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      65
     ]
    ]
   }
  ]
 },
 {
  "id": "11.1NE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-east side",
  "name_zh_cn": "东北面外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      -14.14,
      -14.14
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      45.96,
      45.96
     ]
    ]
   }
  ]
 },
 {
  "id": "11.1E",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "East side",
  "name_zh_cn": "东面外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      -20,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      65,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "11.1SE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-east side",
  "name_zh_cn": "东南面外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      -14.14,
      14.14
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      45.96,
      -45.96
     ]
    ]
   }
  ]
 },
 {
  "id": "11.1S",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South side",
  "name_zh_cn": "南面外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      0,
      20
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      -65
     ]
    ]
   }
  ]
 },
 {
  "id": "11.1SW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-west side",
  "name_zh_cn": "西南面外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      14.14,
      14.14
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -45.96,
      -45.96
     ]
    ]
   }
  ]
 },
 {
  "id": "11.1W",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "West side",
  "name_zh_cn": "西面外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      20,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -65,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "11.1NW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-west side",
  "name_zh_cn": "西北面外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      14.14,
      -14.14
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -45.96,
      45.96
     ]
    ]
   }
  ]
 },
 {
  "id": "11.2N",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North edge",
  "name_zh_cn": "北边缘",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      35
     ],
     [
      0,
      75
     ]
    ]
   }
  ]
 },
 {
  "id": "11.2NE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-east edge",
  "name_zh_cn": "东北边缘",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      24.75,
      24.75
     ],
     [
      53.03,
      53.03
     ]
    ]
   }
  ]
 },
 {
  "id": "11.2E",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "East edge",
  "name_zh_cn": "东边缘",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      35,
      0
     ],
     [
      75,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "11.2SE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-east edge",
  "name_zh_cn": "东南边缘",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      24.75,
      -24.75
     ],
     [
      53.03,
      -53.03
     ]
    ]
   }
  ]
 },
 {
  "id": "11.2S",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South edge",
  "name_zh_cn": "南边缘",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      -35
     ],
     [
      0,
      -75
     ]
    ]
   }
  ]
 },
 {
  "id": "11.2SW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-west edge",
  "name_zh_cn": "西南边缘",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -24.75,
      -24.75
     ],
     [
      -53.03,
      -53.03
     ]
    ]
   }
  ]
 },
 {
  "id": "11.2W",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "West edge",
  "name_zh_cn": "西边缘",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -35,
      0
     ],
     [
      -75,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "11.2NW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-west edge",
  "name_zh_cn": "西北边缘",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 55,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -24.75,
      24.75
     ],
     [
      -53.03,
      53.03
     ]
    ]
   }
  ]
 },
 {
  "id": "11.3N",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North part",
  "name_zh_cn": "北部内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 65,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      35
     ]
    ]
   }
  ]
 },
 {
  "id": "11.3NE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-east part",
  "name_zh_cn": "东北部内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 65,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      24.75,
      24.75
     ]
    ]
   }
  ]
 },
 {
  "id": "11.3E",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "East part",
  "name_zh_cn": "东部内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 65,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      35,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "11.3SE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-east part",
  "name_zh_cn": "东南部内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 65,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      24.75,
      -24.75
     ]
    ]
   }
  ]
 },
 {
  "id": "11.3S",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South part",
  "name_zh_cn": "南部内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 65,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      -35
     ]
    ]
   }
  ]
 },
 {
  "id": "11.3SW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-west part",
  "name_zh_cn": "西南部内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 65,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -24.75,
      -24.75
     ]
    ]
   }
  ]
 },
 {
  "id": "11.3W",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "West part",
  "name_zh_cn": "西部内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 65,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -35,
      0
     ]
    ]
   }
  ]
 },
 {
  "id": "11.3NW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-west part",
  "name_zh_cn": "西北部内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 65,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -24.75,
      24.75
     ]
    ]
   }
  ]
 },
 {
  "id": "11.4N",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North corner (inside)",
  "name_zh_cn": "北角内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      12.5
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      -15
     ],
     [
      0,
      50
     ],
     [
      65,
      -15
     ]
    ]
   }
  ]
 },
 {
  "id": "11.4NE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-east corner (inside)",
  "name_zh_cn": "东北角内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      8.84,
      8.84
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -56.57,
      35.36
     ],
     [
      35.36,
      35.36
     ],
     [
      35.36,
      -56.57
     ]
    ]
   }
  ]
 },
 {
  "id": "11.4E",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "East corner (inside)",
  "name_zh_cn": "东角内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      12.5,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -15,
      -65
     ],
     [
      50,
      0
     ],
     [
      -15,
      65
     ]
    ]
   }
  ]
 },
 {
  "id": "11.4SE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-east corner (inside)",
  "name_zh_cn": "东南角内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      8.84,
      -8.84
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -56.57,
      -35.36
     ],
     [
      35.36,
      -35.36
     ],
     [
      35.36,
      56.57
     ]
    ]
   }
  ]
 },
 {
  "id": "11.4S",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South corner (inside)",
  "name_zh_cn": "南角内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      -12.5
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      15
     ],
     [
      0,
      -50
     ],
     [
      65,
      15
     ]
    ]
   }
  ]
 },
 {
  "id": "11.4SW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-west corner (inside)",
  "name_zh_cn": "西南角内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -8.84,
      -8.84
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      56.57,
      -35.36
     ],
     [
      -35.36,
      -35.36
     ],
     [
      -35.36,
      56.57
     ]
    ]
   }
  ]
 },
 {
  "id": "11.4W",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "West corner (inside)",
  "name_zh_cn": "西角内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -12.5,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      15,
      -65
     ],
     [
      -50,
      0
     ],
     [
      15,
      65
     ]
    ]
   }
  ]
 },
 {
  "id": "11.4NW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-west corner (inside)",
  "name_zh_cn": "西北角内",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -8.84,
      8.84
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      56.57,
      35.36
     ],
     [
      -35.36,
      35.36
     ],
     [
      -35.36,
      -56.57
     ]
    ]
   }
  ]
 },
 {
  "id": "11.5N",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North corner (outside)",
  "name_zh_cn": "北角外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      55
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      65,
      -40
     ],
     [
      0,
      25
     ],
     [
      -65,
      -40
     ]
    ]
   }
  ]
 },
 {
  "id": "11.5NE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-east corner (outside)",
  "name_zh_cn": "东北角外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      43.89,
      43.89
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -69.25,
      22.68
     ],
     [
      22.68,
      22.68
     ],
     [
      22.68,
      -69.25
     ]
    ]
   }
  ]
 },
 {
  "id": "11.5E",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "East corner (outside)",
  "name_zh_cn": "东角外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      55,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -40,
      -65
     ],
     [
      25,
      0
     ],
     [
      -40,
      65
     ]
    ]
   }
  ]
 },
 {
  "id": "11.5SE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-east corner (outside)",
  "name_zh_cn": "东南角外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      43.89,
      -43.89
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -69.25,
      -22.68
     ],
     [
      22.68,
      -22.68
     ],
     [
      22.68,
      69.25
     ]
    ]
   }
  ]
 },
 {
  "id": "11.5S",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South corner (outside)",
  "name_zh_cn": "南角外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      -55
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      65,
      40
     ],
     [
      0,
      -25
     ],
     [
      -65,
      40
     ]
    ]
   }
  ]
 },
 {
  "id": "11.5SW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-west corner (outside)",
  "name_zh_cn": "西南角外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -43.89,
      -43.89
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      69.25,
      -22.68
     ],
     [
      -22.68,
      -22.68
     ],
     [
      -22.68,
      69.25
     ]
    ]
   }
  ]
 },
 {
  "id": "11.5W",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "West corner (outside)",
  "name_zh_cn": "西角外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -55,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      40,
      -65
     ],
     [
      -25,
      0
     ],
     [
      40,
      65
     ]
    ]
   }
  ]
 },
 {
  "id": "11.5NW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-west corner (outside)",
  "name_zh_cn": "西北角外",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -43.89,
      43.89
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      69.25,
      22.68
     ],
     [
      -22.68,
      22.68
     ],
     [
      -22.68,
      -69.25
     ]
    ]
   }
  ]
 },
 {
  "id": "11.6N",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North tip",
  "name_zh_cn": "北端",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      30,
      -65
     ],
     [
      0,
      30
     ],
     [
      -30,
      -65
     ]
    ]
   }
  ]
 },
 {
  "id": "11.6NE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-east tip",
  "name_zh_cn": "东北端",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      42.43,
      42.43
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -67.18,
      -24.75
     ],
     [
      21.21,
      21.21
     ],
     [
      -24.75,
      -67.18
     ]
    ]
   }
  ]
 },
 {
  "id": "11.6E",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "East tip",
  "name_zh_cn": "东端",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      60,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      30
     ],
     [
      30,
      0
     ],
     [
      -65,
      -30
     ]
    ]
   }
  ]
 },
 {
  "id": "11.6SE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-east tip",
  "name_zh_cn": "东南端",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      42.43,
      -42.43
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -67.18,
      24.75
     ],
     [
      21.21,
      -21.21
     ],
     [
      -24.75,
      67.18
     ]
    ]
   }
  ]
 },
 {
  "id": "11.6S",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South tip",
  "name_zh_cn": "南端",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      -60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      30,
      65
     ],
     [
      0,
      -30
     ],
     [
      -30,
      65
     ]
    ]
   }
  ]
 },
 {
  "id": "11.6SW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-west tip",
  "name_zh_cn": "西南端",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -42.43,
      -42.43
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      67.18,
      24.75
     ],
     [
      -21.21,
      -21.21
     ],
     [
      24.75,
      67.18
     ]
    ]
   }
  ]
 },
 {
  "id": "11.6W",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "West tip",
  "name_zh_cn": "西端",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -60,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      65,
      30
     ],
     [
      -30,
      0
     ],
     [
      65,
      -30
     ]
    ]
   }
  ]
 },
 {
  "id": "11.6NW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-west tip",
  "name_zh_cn": "西北端",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      -42.43,
      42.43
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      67.18,
      -24.75
     ],
     [
      -21.21,
      21.21
     ],
     [
      24.75,
      -67.18
     ]
    ]
   }
  ]
 },
 {
  "id": "11.8N",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North end",
  "name_zh_cn": "北尽头",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      -65
     ],
     [
      0,
      65
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -25,
      65
     ],
     [
      25,
      65
     ]
    ]
   }
  ]
 },
 {
  "id": "11.8NE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-east end",
  "name_zh_cn": "东北尽头",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -45.96,
      -45.96
     ],
     [
      45.96,
      45.96
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      28.28,
      63.64
     ],
     [
      63.64,
      28.28
     ]
    ]
   }
  ]
 },
 {
  "id": "11.8E",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "East end",
  "name_zh_cn": "东尽头",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      0
     ],
     [
      65,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      65,
      -25
     ],
     [
      65,
      25
     ]
    ]
   }
  ]
 },
 {
  "id": "11.8SE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-east end",
  "name_zh_cn": "东南尽头",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -45.96,
      45.96
     ],
     [
      45.96,
      -45.96
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      28.28,
      -63.64
     ],
     [
      63.64,
      -28.28
     ]
    ]
   }
  ]
 },
 {
  "id": "11.8S",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South end",
  "name_zh_cn": "南尽头",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      -65
     ],
     [
      0,
      65
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -25,
      -65
     ],
     [
      25,
      -65
     ]
    ]
   }
  ]
 },
 {
  "id": "11.8SW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-west end",
  "name_zh_cn": "西南尽头",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      45.96,
      45.96
     ],
     [
      -45.96,
      -45.96
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -28.28,
      -63.64
     ],
     [
      -63.64,
      -28.28
     ]
    ]
   }
  ]
 },
 {
  "id": "11.8W",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "West end",
  "name_zh_cn": "西尽头",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      0
     ],
     [
      65,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      -25
     ],
     [
      -65,
      25
     ]
    ]
   }
  ]
 },
 {
  "id": "11.8NW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-west end",
  "name_zh_cn": "西北尽头",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      45.96,
      -45.96
     ],
     [
      -45.96,
      45.96
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -28.28,
      63.64
     ],
     [
      -63.64,
      28.28
     ]
    ]
   }
  ]
 },
 {
  "id": "11.14N",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North foot",
  "name_zh_cn": "北面脚下",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 50,
    "points": [
     [
      0,
      -30
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -10,
      80
     ],
     [
      -10,
      40
     ],
     [
      15,
      40
     ]
    ]
   }
  ]
 },
 {
  "id": "11.14NE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-east foot",
  "name_zh_cn": "东北面脚下",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 50,
    "points": [
     [
      -20,
      -20
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      40,
      70
     ],
     [
      40,
      30
     ],
     [
      65,
      30
     ]
    ]
   }
  ]
 },
 {
  "id": "11.14E",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "East foot",
  "name_zh_cn": "东面脚下",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 50,
    "points": [
     [
      -25,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      50,
      20
     ],
     [
      50,
      -20
     ],
     [
      75,
      -20
     ]
    ]
   }
  ]
 },
 {
  "id": "11.14SE",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-east foot",
  "name_zh_cn": "东南面脚下",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 50,
    "points": [
     [
      -20,
      20
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      40,
      -30
     ],
     [
      40,
      -70
     ],
     [
      65,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "11.14S",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South foot",
  "name_zh_cn": "南面脚下",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 50,
    "points": [
     [
      0,
      30
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -10,
      -40
     ],
     [
      -10,
      -80
     ],
     [
      15,
      -80
     ]
    ]
   }
  ]
 },
 {
  "id": "11.14SW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "South-west foot",
  "name_zh_cn": "西南面脚下",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 50,
    "points": [
     [
      20,
      20
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      -30
     ],
     [
      -65,
      -70
     ],
     [
      -40,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "11.14W",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "West foot",
  "name_zh_cn": "西面脚下",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 50,
    "points": [
     [
      25,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -75,
      20
     ],
     [
      -75,
      -20
     ],
     [
      -50,
      -20
     ]
    ]
   }
  ]
 },
 {
  "id": "11.14NW",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "North-west foot",
  "name_zh_cn": "西北面脚下",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 50,
    "points": [
     [
      20,
      -20
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -65,
      70
     ],
     [
      -65,
      30
     ],
     [
      -40,
      30
     ]
    ]
   }
  ]
 },
 {
  "id": "11.7",
  "kind": "G",
  "standard": [
   "2004"
  ],
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Bend",
  "name_zh_cn": "转弯处",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 10,
    "ends": "round",
    "points": [
     [
      35,
      70
     ],
     [
      25,
      62.22
     ],
     [
      -15,
      31.11
     ],
     [
      -25,
      23.33
     ],
     [
      -45,
      7.78
     ],
     [
      -45,
      -7.78
     ],
     [
      -25,
      -23.33
     ],
     [
      -15,
      -31.11
     ],
     [
      25,
      -62.22
     ],
     [
      35,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "11.9",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Upper part",
  "name_zh_cn": "较高处",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      52.5
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -30,
      60
     ],
     [
      -30,
      -60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      30,
      60
     ],
     [
      30,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "11.10",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Lower part",
  "name_zh_cn": "较低处",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      -52.5
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -30,
      60
     ],
     [
      -30,
      -60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      30,
      60
     ],
     [
      30,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "11.11",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Top",
  "name_zh_cn": "顶部",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      52.5
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -28,
      -60
     ],
     [
      -28,
      25
     ],
     [
      28,
      25
     ],
     [
      28,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "11.12",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Beneath",
  "name_zh_cn": "底下",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      -22.5
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -50,
      -30
     ],
     [
      -50,
      30
     ],
     [
      50,
      30
     ],
     [
      50,
      -30
     ]
    ]
   }
  ]
 },
 {
  "id": "11.13",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Foot",
  "name_zh_cn": "脚下（无指示方位）",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      -30
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -30,
      60
     ],
     [
      -30,
      -60
     ],
     [
      30,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "11.15",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Between",
  "name_zh_cn": "两者之间",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 12.5,
    "points": [
     [
      0,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -60,
      40
     ],
     [
      60,
      40
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 10,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -60,
      -40
     ],
     [
      60,
      -40
     ]
    ]
   }
  ]
 },
 {
  "id": "11.15single",
  "kind": "G",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Between (objects of same kind)",
  "name_zh_cn": "两者之间 (相同特征)",
  "size_is_depth": false,
  "strokes": []
 },
 {
  "id": "12.1",
  "kind": "H",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "First aid post",
  "name_zh_cn": "急救站",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "filled-polygon",
    "points": [
     [
      -20,
      60
     ],
     [
      20,
      60
     ],
     [
      20,
      20
     ],
     [
      60,
      20
     ],
     [
      60,
      -20
     ],
     [
      20,
      -20
     ],
     [
      20,
      -60
     ],
     [
      -20,
      -60
     ],
     [
      -20,
      -20
     ],
     [
      -60,
      -20
     ],
     [
      -60,
      20
     ],
     [
      -20,
      20
     ]
    ]
   }
  ]
 },
 {
  "id": "12.2",
  "kind": "H",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Refreshment point",
  "name_zh_cn": "补给点",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      60,
      55
     ],
     [
      60,
      63.3
     ],
     [
      33.1,
      70
     ],
     [
      0,
      70
     ],
     [
      -33.1,
      70
     ],
     [
      -60,
      63.3
     ],
     [
      -60,
      55
     ],
     [
      -60,
      46.7
     ],
     [
      -33.1,
      40
     ],
     [
      0,
      40
     ],
     [
      33.1,
      40
     ],
     [
      60,
      46.7
     ],
     [
      60,
      55
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      40,
      -60
     ],
     [
      40,
      -65.5
     ],
     [
      22.05,
      -70
     ],
     [
      0,
      -70
     ],
     [
      -22.05,
      -70
     ],
     [
      -40,
      -65.5
     ],
     [
      -40,
      -60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      60,
      55
     ],
     [
      40,
      -60
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -60,
      55
     ],
     [
      -40,
      -60
     ]
    ]
   }
  ]
 },
 {
  "id": "12.3",
  "kind": "H",
  "standard": [
   "2004"
  ],
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Radio or TV control",
  "name_zh_cn": "无线电或电视检查点",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      40,
      70
     ],
     [
      -30,
      0
     ],
     [
      30,
      0
     ],
     [
      -40,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "12.4",
  "kind": "H",
  "standard": null,
  "box": {
   "width": 200,
   "height": 200
  },
  "name_en": "Control check",
  "name_zh_cn": "人员驻守的检查点",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "disc",
    "radius": 20,
    "points": [
     [
      0,
      53
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -35,
      -70
     ],
     [
      0,
      -20
     ],
     [
      35,
      -70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -35,
      0
     ],
     [
      0,
      20
     ],
     [
      35,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      0,
      -20
     ],
     [
      0,
      50
     ]
    ]
   }
  ]
 },
 {
  "id": "13.1",
  "kind": "W",
  "standard": null,
  "box": {
   "width": 1600,
   "height": 200
  },
  "name_en": "Taped route away from control",
  "name_zh_cn": "离开检查点后，有指定路线",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      -700,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -625,
      0
     ],
     [
      -510,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -480,
      0
     ],
     [
      -360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -330,
      0
     ],
     [
      -210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      620,
      0
     ],
     [
      510,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      480,
      0
     ],
     [
      360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      330,
      0
     ],
     [
      210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      555,
      70
     ],
     [
      625,
      0
     ],
     [
      555,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "13.2",
  "kind": "W",
  "standard": null,
  "box": {
   "width": 1600,
   "height": 200
  },
  "name_en": "Taped route between controls",
  "name_zh_cn": "两检查点之间，有指定路线",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      -700,
      0
     ]
    ]
   },
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      700,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -625,
      0
     ],
     [
      -510,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -480,
      0
     ],
     [
      -360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -330,
      0
     ],
     [
      -210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      620,
      0
     ],
     [
      510,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      480,
      0
     ],
     [
      360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      330,
      0
     ],
     [
      210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      555,
      70
     ],
     [
      625,
      0
     ],
     [
      555,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "13.3",
  "kind": "X",
  "standard": null,
  "box": {
   "width": 1600,
   "height": 200
  },
  "name_en": "Mandatory crossing point or points",
  "name_zh_cn": "强制选手必须通越的点",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -150,
      70
     ],
     [
      -80,
      0
     ],
     [
      80,
      0
     ],
     [
      150,
      70
     ]
    ]
   },
   {
    "type": "polybezier",
    "thickness": 12.5,
    "ends": "round",
    "points": [
     [
      -150,
      -70
     ],
     [
      -80,
      0
     ],
     [
      80,
      0
     ],
     [
      150,
      -70
     ]
    ]
   },
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      -700,
      0
     ]
    ]
   },
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      700,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -555,
      70
     ],
     [
      -625,
      0
     ],
     [
      -555,
      -70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      555,
      70
     ],
     [
      625,
      0
     ],
     [
      555,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "13.4",
  "kind": "X",
  "standard": null,
  "box": {
   "width": 1600,
   "height": 200
  },
  "name_en": "Mandatory passage",
  "name_zh_cn": "强制选手必须通越的通道",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      -700,
      0
     ]
    ]
   },
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      700,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -555,
      70
     ],
     [
      -625,
      0
     ],
     [
      -555,
      -70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      555,
      70
     ],
     [
      625,
      0
     ],
     [
      555,
      -70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -300,
      70
     ],
     [
      -250,
      20
     ],
     [
      250,
      20
     ],
     [
      300,
      70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -300,
      -70
     ],
     [
      -250,
      -20
     ],
     [
      250,
      -20
     ],
     [
      300,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "13.5",
  "kind": "W",
  "standard": null,
  "box": {
   "width": 1600,
   "height": 200
  },
  "name_en": "Map exchange",
  "name_zh_cn": "换图区",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      -700,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -625,
      0
     ],
     [
      -510,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -480,
      0
     ],
     [
      -360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -330,
      0
     ],
     [
      -210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      620,
      0
     ],
     [
      510,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      480,
      0
     ],
     [
      360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      330,
      0
     ],
     [
      210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      555,
      70
     ],
     [
      625,
      0
     ],
     [
      555,
      -70
     ]
    ]
   },
   {
    "type": "polygon",
    "thickness": 10,
    "corners": "round",
    "points": [
     [
      700,
      70
     ],
     [
      760.6,
      -35
     ],
     [
      639.4,
      -35
     ]
    ]
   }
  ]
 },
 {
  "id": "13.5control",
  "kind": "Y",
  "standard": null,
  "box": {
   "width": 1600,
   "height": 200
  },
  "name_en": "Map exchange at a control",
  "name_zh_cn": "换图区在检查点",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      -700,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -625,
      0
     ],
     [
      -510,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -480,
      0
     ],
     [
      -360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -330,
      0
     ],
     [
      -210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      620,
      0
     ],
     [
      510,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      480,
      0
     ],
     [
      360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      330,
      0
     ],
     [
      210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      555,
      70
     ],
     [
      625,
      0
     ],
     [
      555,
      -70
     ]
    ]
   },
   {
    "type": "polygon",
    "thickness": 10,
    "corners": "round",
    "points": [
     [
      700,
      70
     ],
     [
      760.6,
      -35
     ],
     [
      639.4,
      -35
     ]
    ]
   }
  ]
 },
 {
  "id": "15.6",
  "kind": "Y",
  "standard": [
   "2018"
  ],
  "box": {
   "width": 1600,
   "height": 200
  },
  "name_en": "Map flip",
  "name_zh_cn": "地图翻面",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polygon",
    "thickness": 12.5,
    "corners": "round",
    "points": [
     [
      -140,
      -70
     ],
     [
      140,
      -70
     ],
     [
      140,
      70
     ],
     [
      -140,
      70
     ]
    ]
   },
   {
    "type": "filled-polygon",
    "points": [
     [
      125,
      58
     ],
     [
      125,
      -6
     ],
     [
      45,
      26
     ]
    ]
   },
   {
    "type": "filled-polybezier",
    "points": [
     [
      120,
      42
     ],
     [
      120,
      32
     ],
     [
      120,
      20
     ],
     [
      120,
      10
     ],
     [
      140,
      10
     ],
     [
      190,
      3
     ],
     [
      190,
      -21
     ],
     [
      190,
      -42
     ],
     [
      166,
      -52
     ],
     [
      148,
      -58
     ],
     [
      183,
      -58
     ],
     [
      215,
      -40
     ],
     [
      215,
      -10
     ],
     [
      215,
      25
     ],
     [
      145,
      42
     ],
     [
      120,
      42
     ]
    ]
   }
  ]
 },
 {
  "id": "13.6",
  "kind": "V",
  "standard": null,
  "box": {
   "width": 1600,
   "height": 200
  },
  "name_en": "Map issue point",
  "name_zh_cn": "取图点",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -760,
      -50
     ],
     [
      -760,
      50
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -760,
      0
     ],
     [
      -660,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -630,
      0
     ],
     [
      -510,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -480,
      0
     ],
     [
      -360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -330,
      0
     ],
     [
      -210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      620,
      0
     ],
     [
      510,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      480,
      0
     ],
     [
      360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      330,
      0
     ],
     [
      210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      555,
      70
     ],
     [
      625,
      0
     ],
     [
      555,
      -70
     ]
    ]
   },
   {
    "type": "polygon",
    "thickness": 10,
    "corners": "round",
    "points": [
     [
      700,
      70
     ],
     [
      760.6,
      -35
     ],
     [
      639.4,
      -35
     ]
    ]
   }
  ]
 },
 {
  "id": "14.1",
  "kind": "Z",
  "standard": null,
  "box": {
   "width": 1600,
   "height": 200
  },
  "name_en": "Taped route to finish",
  "name_zh_cn": "至终点为指定路线。",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      -700,
      0
     ]
    ]
   },
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      700,
      0
     ]
    ]
   },
   {
    "type": "circle",
    "thickness": 10,
    "radius": 50,
    "points": [
     [
      700,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -625,
      0
     ],
     [
      -510,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -480,
      0
     ],
     [
      -360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -330,
      0
     ],
     [
      -210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      620,
      0
     ],
     [
      510,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      480,
      0
     ],
     [
      360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      330,
      0
     ],
     [
      210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      555,
      70
     ],
     [
      625,
      0
     ],
     [
      555,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "14.2",
  "kind": "Z",
  "standard": null,
  "box": {
   "width": 1600,
   "height": 200
  },
  "name_en": "Navigate to finish funnel",
  "name_zh_cn": "依指示汇集进入终点赛道",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      -700,
      0
     ]
    ]
   },
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      700,
      0
     ]
    ]
   },
   {
    "type": "circle",
    "thickness": 10,
    "radius": 50,
    "points": [
     [
      700,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -550,
      70
     ],
     [
      -480,
      0
     ],
     [
      -550,
      -70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -480,
      0
     ],
     [
      -360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -330,
      0
     ],
     [
      -210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      620,
      0
     ],
     [
      510,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      480,
      0
     ],
     [
      360,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      330,
      0
     ],
     [
      210,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      555,
      70
     ],
     [
      625,
      0
     ],
     [
      555,
      -70
     ]
    ]
   }
  ]
 },
 {
  "id": "14.3",
  "kind": "Z",
  "standard": null,
  "box": {
   "width": 1600,
   "height": 200
  },
  "name_en": "Navigate to finish (no tapes)",
  "name_zh_cn": "依前进方向指示进入终点 (无指定路线)。",
  "size_is_depth": false,
  "strokes": [
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      -700,
      0
     ]
    ]
   },
   {
    "type": "circle",
    "thickness": 10,
    "radius": 70,
    "points": [
     [
      700,
      0
     ]
    ]
   },
   {
    "type": "circle",
    "thickness": 10,
    "radius": 50,
    "points": [
     [
      700,
      0
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      -555,
      70
     ],
     [
      -625,
      0
     ],
     [
      -555,
      -70
     ]
    ]
   },
   {
    "type": "polyline",
    "thickness": 12.5,
    "ends": "round",
    "corners": "round",
    "points": [
     [
      555,
      70
     ],
     [
      625,
      0
     ],
     [
      555,
      -70
     ]
    ]
   }
  ]
 }
];
