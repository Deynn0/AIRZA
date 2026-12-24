export interface PopularPurifier {
  id: string;
  name: string;
  tagline: string;
  cadr_m3_hr: number;
  priceLabel: string;
  imagePath: string | null;
}

export const POPULAR_PURIFIERS: PopularPurifier[] = [
  {
    id: 'none',
    name: 'No Purifier',
    tagline: 'Baseline indoor air without mechanical filtration',
    cadr_m3_hr: 0,
    priceLabel: '₹0',
    imagePath: null,
  },
  {
    id: 'compact-hepa',
    name: 'Compact Desk HEPA',
    tagline: 'Ideal for small study rooms & bedrooms',
    cadr_m3_hr: 160,
    priceLabel: '₹6,999',
    imagePath: null,
  },
  {
    id: 'mi-4-lite',
    name: 'Smart HEPA 360',
    tagline: 'True HEPA H13 for medium bedrooms',
    cadr_m3_hr: 360,
    priceLabel: '₹11,999',
    imagePath: null,
  },
  {
    id: 'coway-150',
    name: 'GreenHEPA Tower',
    tagline: 'High-efficiency filtration for living rooms',
    cadr_m3_hr: 450,
    priceLabel: '₹16,499',
    imagePath: null,
  },
  {
    id: 'dyson-big-quiet',
    name: 'Pro Studio Purifier',
    tagline: 'High-CADR unit for large open-plan rooms',
    cadr_m3_hr: 650,
    priceLabel: '₹32,900',
    imagePath: null,
  },
];
