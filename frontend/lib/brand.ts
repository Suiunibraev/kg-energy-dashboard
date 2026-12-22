/**
 * The public name of the site, in one place.
 *
 * Owner decision of 2026-12-20 (KNOWN_ISSUES DOC-03): the site keeps its descriptive name,
 * "Kyrgyzstan Water & Energy Intelligence", and adds "by DALA". The name is not translated:
 * the header, home page and browser titles are English only, and DALA is a proper noun.
 * The API title in `backend/app/main.py` and the legacy Streamlit titles in `app.py` repeat
 * this wording and must be changed together with it.
 */
export const BRAND = {
  /** Large first line of the logo and the home page headline. */
  country: "KYRGYZSTAN",
  /** Second line of the logo and the home page headline. */
  descriptor: "Water & Energy Intelligence",
  fullName: "Kyrgyzstan Water & Energy Intelligence",
  product: "DALA",
  byline: "by DALA",
  /** Browser title of the home page. */
  titleDefault: "Kyrgyzstan · Water & Energy Intelligence, by DALA",
  /** Browser title of every other page; Next.js replaces %s with the page's own title. */
  titleTemplate: "%s · Kyrgyzstan Water & Energy, by DALA",
  /** Accessible name of the logo link in the header. */
  homeLabel: "Kyrgyzstan Water & Energy Intelligence, by DALA, home",
} as const;
