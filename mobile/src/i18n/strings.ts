import type {
  AlternativeResult,
  P90AdvantageInfo,
  Preference,
  TradeoffInfo,
  WeatherAttribution,
  WeatherFilter,
  WeatherStatus,
  Weekday,
} from "../types/comparison";

export type Locale = "he" | "en";

export function isRTL(locale: Locale): boolean {
  return locale === "he";
}

export interface UiStrings {
  appTitle: string;
  screenCompare: string;
  screenResults: string;
  screenEvidence: string;
  toggleLangLabel: string;
  demoBadge: string;
  demoCompleteLabel: string;
  demoSparseLabel: string;
  demoSectionTitle: string;
  demoSectionHint: string;
  demoDisabledNotice: string;
  originLabel: string;
  originPlaceholder: string;
  destinationLabel: string;
  destinationPlaceholder: string;
  destinationNeedsOrigin: string;
  swapStops: string;
  swapStopsHint: string;
  loadMoreStops: string;
  noStopsFound: string;
  searchingStops: string;
  weekdayLabel: string;
  boardHourLabel: string;
  boardHourHint: string;
  dayOffsetLabel: string;
  dayOffsetSame: string;
  dayOffsetAfterMidnight: string;
  dayOffsetHint: string;
  preferenceLabel: string;
  weatherLabel: string;
  findLinesButton: string;
  findingLines: string;
  candidatesSectionTitle: string;
  selectTwoLinesHint: string;
  singleOptionHeadline: string;
  openSingleEvidenceButton: string;
  compareButton: string;
  comparing: string;
  loadingResults: string;
  historicalBadge: string;
  recommendedBadge: string;
  tieBadge: string;
  tieHeadline: string;
  tieSubtext: string;
  closeMarginNote: string;
  insufficientEvidenceHeadline: string;
  noHistoryHeadline: string;
  chooseVariantHeadline: string;
  scoreLabel: string;
  typicalLabel: string;
  p90Label: string;
  tooFewObservations: string;
  scheduledCountLabel: string;
  retainedCountLabel: string;
  timedSegmentsLabel: string;
  showEvidenceButton: string;
  editSelectionButton: string;
  changeHourButton: string;
  changeStopsButton: string;
  retryButton: string;
  backToResultsButton: string;
  showAllWeatherButton: string;
  weatherGapBannerTitle: string;
  weatherFallbackSummaryPrefix: string;
  staleHistoryWarning: string;
  previousResultBanner: string;
  previousResultTimestampLabel: string;
  errorLoadFailedTitle: string;
  errorUnavailableBody: string;
  errorNetworkBody: string;
  errorTimeoutBody: string;
  errorGenericBody: string;
  evidenceCountsTitle: string;
  matchedOfPlanned: string;
  onTimeOfValidDest: string;
  destinationCoverageLabel: string;
  validPairsLabel: string;
  pairCoverageLabel: string;
  availableDatesLabel: string;
  sharedDatesTitle: string;
  excludedDatesTitle: string;
  noExcludedDates: string;
  durationExplanationTitle: string;
  scoreDisclaimerTitle: string;
  scoreDisclaimerBody: string;
  weatherBreakdownTitle: string;
  weatherMatchedRidesLabel: string;
  weatherDryLabel: string;
  weatherWetLabel: string;
  weatherDiffLabel: string;
  weatherAssociationNote: string;
  weatherAttributionDefault: string;
  freshnessTitle: string;
  latestServiceDateLabel: string;
  asOfDateLabel: string;
  thresholdsTitle: string;
  noActiveResult: string;
  returnHomeButton: string;
  directionPrefix: string;
  linePrefix: string;
  sharedDaysSuffix: string;
  israelTimeShort: string;
  hourDecrementA11y: string;
  hourIncrementA11y: string;
}

const HE_STRINGS: UiStrings = {
  appTitle: "השוואת קווי אוטובוס",
  screenCompare: "השוואת קווים",
  screenResults: "תוצאות",
  screenEvidence: "נתונים וראיות",
  toggleLangLabel: "EN",
  demoBadge: "נתוני הדגמה · Demo",
  demoCompleteLabel: "דוגמה מלאה (A מול B)",
  demoSparseLabel: "דוגמה חלקית (71 מול 83)",
  demoSectionTitle: "דוגמאות מהירות",
  demoSectionHint: "טעינה ישירה משרת ה-API ללא חיפוש תחנות (אם הופעל בשרת).",
  demoDisabledNotice: "מצב הדגמה כבוי בשרת זה. ניתן להמשיך בחיפוש תחנות רגיל.",
  originLabel: "תחנת עלייה (מוצא)",
  originPlaceholder: "חפש לפי שם תחנה, עיר או קוד תחנה...",
  destinationLabel: "תחנת ירידה (יעד)",
  destinationPlaceholder: "חפש תחנת יעד בהמשך הקו...",
  destinationNeedsOrigin: "בחר תחנת עלייה כדי לחפש תחנות יעד זמינות בהמשך הקו.",
  swapStops: "החלף תחנות",
  swapStopsHint: "תחנות בכיוון ההפוך עשויות לשאת קוד שונה; הבחירה תאומת מחדש.",
  loadMoreStops: "טען עוד תוצאות",
  noStopsFound: "לא נמצאה תחנה מתאימה בנתונים שנטענו. נסו שם או מספר תחנה אחר.",
  searchingStops: "מחפש תחנות...",
  weekdayLabel: "יום בשבוע",
  boardHourLabel: "שעת עלייה מתוכננת",
  boardHourHint: "זמן הגעה מתוכנן לתחנת העלייה בשעון ישראל (Asia/Jerusalem).",
  dayOffsetLabel: "שיוך יום שירות",
  dayOffsetSame: "באותו יום שירות (0)",
  dayOffsetAfterMidnight: "אחרי חצות · יום שירות קודם (+1)",
  dayOffsetHint: "לדוגמה: 00:30 במוצאי שישי שייך לשירות יום שישי (+1).",
  preferenceLabel: "העדפת השוואה",
  weatherLabel: "תנאי מזג אוויר",
  findLinesButton: "חפש קווים ישירים",
  findingLines: "מחפש קווים...",
  candidatesSectionTitle: "אימות קווים",
  selectTwoLinesHint: "נמצאו יותר משני קווים. בחר בדיוק שניים להשוואה:",
  singleOptionHeadline: "רק קו ישיר אחד משרת את זוג התחנות בסדר זה בהיסטוריה שנטענה.",
  openSingleEvidenceButton: "הצג נתוני קו",
  compareButton: "השווה קווים",
  comparing: "מבצע השוואה...",
  loadingResults: "טוען תוצאות השוואה...",
  historicalBadge: "היסטורי",
  recommendedBadge: "מומלץ",
  tieBadge: "שוויון",
  tieHeadline: "שוויון בין הקווים",
  tieSubtext: "לשני הקווים ביצועים זהים לפי ההעדפה שנבחרה. הסדר אינו מצביע על עדיפות.",
  closeMarginNote: "הפער בין הציונים המעוגלים צמוד מאוד; העדיפות נקבעה לפי הערך המדויק.",
  insufficientEvidenceHeadline: "אין מספיק נתונים כדי להמליץ על קו",
  noHistoryHeadline: "אין היסטוריה עבור הבחירה הנוכחית",
  chooseVariantHeadline: "נדרש אימות חלופות קו",
  scoreLabel: "ציון אמינות",
  typicalLabel: "חצי מהנסיעות",
  p90Label: "9 מתוך 10 נסיעות",
  tooFewObservations: "אין מספיק תצפיות",
  scheduledCountLabel: "מתוכננות",
  retainedCountLabel: "נשמרו",
  timedSegmentsLabel: "מקטעים מדודים",
  showEvidenceButton: "הצג ראיות ונתונים",
  editSelectionButton: "ערוך בחירה",
  changeHourButton: "שנה שעה",
  changeStopsButton: "שנה תחנות",
  retryButton: "נסה שוב",
  backToResultsButton: "חזרה לתוצאות",
  showAllWeatherButton: "הצג את כל תנאי מזג האוויר",
  weatherGapBannerTitle: "נתוני מזג האוויר חלקיים או אינם מספיקים לסינון זה",
  weatherFallbackSummaryPrefix: "תוצאת בסיס לכל מזגי האוויר זמינה",
  staleHistoryWarning: "לתשומת ליבך: טווח ההיסטוריה המוצג אינו עדכני להיום.",
  previousResultBanner: "תוצאה קודמת (שייכת לסינון קודם — לא לבקשה שנכשלה)",
  previousResultTimestampLabel: "נשמר בשעה",
  errorLoadFailedTitle: "לא ניתן לטעון את תוצאות ההשוואה",
  errorUnavailableBody: "נתוני ההשוואה אינם זמינים כרגע באופן זמני. ניתן לנסות שוב.",
  errorNetworkBody: "לא ניתן להתחבר לשרת. בדוק את חיבור הרשת ונסה שוב.",
  errorTimeoutBody: "הבקשה ארכה זמן רב מדי. ניתן לנסות שוב.",
  errorGenericBody: "אירעה שגיאה בטעינת הנתונים. ניתן לנסות שוב.",
  evidenceCountsTitle: "ספירות ותצפיות לפי קו",
  matchedOfPlanned: "נסיעות מאומתות מתוך מתוכננות",
  onTimeOfValidDest: "הגעות בזמן מתוך תצפיות יעד תקינות",
  destinationCoverageLabel: "כיסוי יעד",
  validPairsLabel: "מקטעים מדודים (זוגות תקינים)",
  pairCoverageLabel: "כיסוי מקטעים",
  availableDatesLabel: "ימים זמינים / משותפים",
  sharedDatesTitle: "תאריכים משותפים שנכללו",
  excludedDatesTitle: "תאריכים שהוחרגו",
  noExcludedDates: "לא הוחרגו תאריכים בטווח שנבחר.",
  durationExplanationTitle: "כמה זמן ארכו הנסיעות שנמדדו?",
  scoreDisclaimerTitle: "מה מודד ציון האמינות?",
  scoreDisclaimerBody:
    "ציון האמינות משלב את שיעור הנסיעות המתוכננות שנמצא להן דיווח ביצוע עם שיעור ההגעה בזמן לתחנת היעד. הוא מבוסס על נתוני עבר ואינו מבטיח הגעה בזמן. דיווח GPS חסר אינו מוכיח שהנסיעה בוטלה.",
  weatherBreakdownTitle: "פירוט לפי מזג אוויר",
  weatherMatchedRidesLabel: "נסיעות עם תצפית מזג אוויר",
  weatherDryLabel: "9 מתוך 10 נסיעות במזג אוויר יבש",
  weatherWetLabel: "9 מתוך 10 נסיעות בגשם",
  weatherDiffLabel: "פער גשום מול יבש",
  weatherAssociationNote:
    "הבדלים בימים גשומים מתארים קשר סטטיסטי שנצפה בהיסטוריה ואינם מוכיחים סיבתיות ישירה.",
  weatherAttributionDefault: "נתוני מזג אוויר: Open-Meteo (רישיון CC BY 4.0).",
  freshnessTitle: "עדכניות הנתונים",
  latestServiceDateLabel: "יום שירות אחרון זמין",
  asOfDateLabel: "נכון לתאריך",
  thresholdsTitle: "ספי ראיות מינימליים",
  noActiveResult: "אין תוצאת השוואה פעילה להצגה.",
  returnHomeButton: "חזרה למסך ההשוואה",
  directionPrefix: "כיוון",
  linePrefix: "קו",
  sharedDaysSuffix: "ימים משותפים",
  israelTimeShort: "שעון ישראל",
  hourDecrementA11y: "הפחת שעת עלייה",
  hourIncrementA11y: "הוסף שעת עלייה",
};

const EN_STRINGS: UiStrings = {
  appTitle: "Bus Route Compare",
  screenCompare: "Compare buses",
  screenResults: "Results",
  screenEvidence: "Evidence",
  toggleLangLabel: "עב",
  demoBadge: "Demo data",
  demoCompleteLabel: "Complete example (A vs B)",
  demoSparseLabel: "Limited evidence (71 vs 83)",
  demoSectionTitle: "Quick examples",
  demoSectionHint: "Loads directly from the API without stop lookup (when enabled on server).",
  demoDisabledNotice: "Demo examples are disabled on this server. You can still search stops normally.",
  originLabel: "Origin stop",
  originPlaceholder: "Search by stop name, city, or stop code...",
  destinationLabel: "Destination stop",
  destinationPlaceholder: "Search reachable downstream stops...",
  destinationNeedsOrigin: "Select an origin stop first to search downstream destinations.",
  swapStops: "Swap stops",
  swapStopsHint: "Opposite platforms may have different stop codes; candidates will be looked up again.",
  loadMoreStops: "Load more",
  noStopsFound: "No matching stop in the loaded data. Try another stop name or code.",
  searchingStops: "Searching stops...",
  weekdayLabel: "Service day",
  boardHourLabel: "Scheduled boarding hour",
  boardHourHint: "Scheduled arrival at the boarding stop in Israel time (Asia/Jerusalem).",
  dayOffsetLabel: "Service-day offset",
  dayOffsetSame: "Same service day (0)",
  dayOffsetAfterMidnight: "After midnight · previous service day (+1)",
  dayOffsetHint: "Example: 00:30 Saturday on Friday service uses Friday + offset 1.",
  preferenceLabel: "Preference",
  weatherLabel: "Weather",
  findLinesButton: "Find direct lines",
  findingLines: "Finding lines...",
  candidatesSectionTitle: "Confirm lines",
  selectTwoLinesHint: "More than two lines serve this pair. Select exactly two to compare:",
  singleOptionHeadline: "Only one direct line serves these stops in this order in the loaded history.",
  openSingleEvidenceButton: "Show line evidence",
  compareButton: "Compare",
  comparing: "Comparing...",
  loadingResults: "Loading comparison...",
  historicalBadge: "Historical",
  recommendedBadge: "Recommended",
  tieBadge: "Tie",
  tieHeadline: "Both lines are tied",
  tieSubtext: "Both lines performed identically for this preference. Position does not imply a winner.",
  closeMarginNote: "Displayed rounded scores are equal; ranking used exact unrounded values.",
  insufficientEvidenceHeadline: "Too little evidence to recommend a line",
  noHistoryHeadline: "No history for this selection",
  chooseVariantHeadline: "Line disambiguation required",
  scoreLabel: "Reliability score",
  typicalLabel: "Half of trips",
  p90Label: "9 in 10 trips",
  tooFewObservations: "Too few observations",
  scheduledCountLabel: "Scheduled",
  retainedCountLabel: "Retained",
  timedSegmentsLabel: "Timed segments",
  showEvidenceButton: "Show evidence",
  editSelectionButton: "Edit selection",
  changeHourButton: "Change hour",
  changeStopsButton: "Change stops",
  retryButton: "Retry",
  backToResultsButton: "Back to results",
  showAllWeatherButton: "Show all conditions",
  weatherGapBannerTitle: "Not enough weather-matched observations for this filter",
  weatherFallbackSummaryPrefix: "An all-conditions baseline is available",
  staleHistoryWarning: "Note: The loaded history range is stale relative to today.",
  previousResultBanner: "Previous result (from earlier filters — not the failed request)",
  previousResultTimestampLabel: "Loaded at",
  errorLoadFailedTitle: "Could not load comparison",
  errorUnavailableBody: "Transit comparison data is temporarily unavailable. Please try again.",
  errorNetworkBody: "Could not reach the server. Check your connection and retry.",
  errorTimeoutBody: "The request timed out. Please retry.",
  errorGenericBody: "Something went wrong while loading results. Please retry.",
  evidenceCountsTitle: "Sample counts per line",
  matchedOfPlanned: "Matched rides out of planned",
  onTimeOfValidDest: "On-time arrivals out of valid destination observations",
  destinationCoverageLabel: "Destination coverage",
  validPairsLabel: "Timed segments (valid pairs)",
  pairCoverageLabel: "Segment coverage",
  availableDatesLabel: "Available / shared dates",
  sharedDatesTitle: "Shared dates included",
  excludedDatesTitle: "Excluded dates",
  noExcludedDates: "No dates were excluded in this range.",
  durationExplanationTitle: "How long did the measured trips take?",
  scoreDisclaimerTitle: "About the reliability score",
  scoreDisclaimerBody:
    "The reliability score combines the share of scheduled trips matched to service records with the share of measured arrivals that were on time at the destination. Past results do not guarantee an on-time arrival. Missing GPS data alone does not prove a cancellation.",
  weatherBreakdownTitle: "Weather breakdown",
  weatherMatchedRidesLabel: "Weather-matched rides",
  weatherDryLabel: "9 in 10 dry-weather trips",
  weatherWetLabel: "9 in 10 wet-weather trips",
  weatherDiffLabel: "Wet vs dry diff",
  weatherAssociationNote:
    "Differences on rainy days describe an observed historical association, not direct causation.",
  weatherAttributionDefault: "Weather data by Open-Meteo (CC BY 4.0).",
  freshnessTitle: "Data freshness",
  latestServiceDateLabel: "Latest available service date",
  asOfDateLabel: "As of date",
  thresholdsTitle: "Evidence thresholds",
  noActiveResult: "No active comparison result to display.",
  returnHomeButton: "Back to Compare",
  directionPrefix: "Dir.",
  linePrefix: "Line",
  sharedDaysSuffix: "shared dates",
  israelTimeShort: "Israel time",
  hourDecrementA11y: "Decrease boarding hour",
  hourIncrementA11y: "Increase boarding hour",
};

export function getStrings(locale: Locale): UiStrings {
  return locale === "he" ? HE_STRINGS : EN_STRINGS;
}

export const WEEKDAY_OPTIONS: Weekday[] = ["all", "sun", "mon", "tue", "wed", "thu", "fri", "sat"];

const WEEKDAY_LABELS: Record<Locale, Record<Weekday, string>> = {
  he: {
    all: "כל הימים",
    sun: "ראשון",
    mon: "שני",
    tue: "שלישי",
    wed: "רביעי",
    thu: "חמישי",
    fri: "שישי",
    sat: "שבת",
  },
  en: {
    all: "All days",
    sun: "Sun",
    mon: "Mon",
    tue: "Tue",
    wed: "Wed",
    thu: "Thu",
    fri: "Fri",
    sat: "Sat",
  },
};

export function getWeekdayLabel(weekday: Weekday, locale: Locale): string {
  return WEEKDAY_LABELS[locale][weekday] ?? weekday;
}

const PREFERENCE_LABELS: Record<Locale, Record<Preference, string>> = {
  he: {
    reliable: "אמינות מרבית",
    fastest: "הנסיעה המהירה ביותר",
  },
  en: {
    reliable: "Most reliable",
    fastest: "Fastest typical trip",
  },
};

export function getPreferenceLabel(preference: Preference, locale: Locale): string {
  return PREFERENCE_LABELS[locale][preference] ?? preference;
}

const WEATHER_LABELS: Record<Locale, Record<WeatherFilter, string>> = {
  he: {
    all: "כל התנאים",
    dry: "יבש",
    wet: "גשום",
  },
  en: {
    all: "All",
    dry: "Dry",
    wet: "Wet",
  },
};

export function getWeatherLabel(weather: WeatherFilter, locale: Locale): string {
  return WEATHER_LABELS[locale][weather] ?? weather;
}

const WEATHER_STATUS_LABELS: Record<Locale, Record<WeatherStatus, string>> = {
  he: {
    complete: "מלא",
    partial: "חלקי",
    unavailable: "לא זמין",
  },
  en: {
    complete: "Complete",
    partial: "Partial",
    unavailable: "Unavailable",
  },
};

export function getWeatherStatusLabel(status: WeatherStatus, locale: Locale): string {
  return WEATHER_STATUS_LABELS[locale][status] ?? status;
}

const REASON_LABELS: Record<Locale, Record<string, string>> = {
  he: {
    too_few_dates: "פחות מ-4 תאריכים משותפים עם נתונים תקינים לשני הקווים.",
    too_few_destination_samples: "פחות מ-20 תצפיות הגעה תקינות ליעד.",
    too_few_wet_dates: "אין מספיק תאריכים גשומים עם נתונים תקינים לשני הקווים.",
    too_few_dry_dates: "אין מספיק תאריכים יבשים עם נתונים תקינים לשני הקווים.",
    weather_unavailable: "נתוני מזג אוויר אינם זמינים עבור טווח זה.",
    no_history: "לא נמצאו נסיעות מתוכננות בטווח ובסינון שנבחרו.",
    single_option: "רק קו ישיר אחד נמצא עבור זוג התחנות בסדר זה.",
    ambiguous_variant: "מפתח הקו מתאים ליותר מחלופה אחת; יש לבחור מפעיל או כיוון.",
    ambiguous_loop: "נסיעות עם מספר ביקורים באותה תחנה (קו סיבובי) דורשות אימות.",
    multiple_variants: "נמצאו יותר משני קווים ישירים; יש לבחור שניים להשוואה.",
    too_few_planned: "פחות מ-20 נסיעות מתוכננות בטווח המשותף.",
    low_destination_coverage: "שיעור תצפיות היעד נמוך מ-30% מהנסיעות המאומתות.",
    too_few_paired_samples: "פחות מ-20 מקטעים מדודים (מוצא ויעד יחד).",
    too_few_pair_dates: "פחות מ-4 תאריכים עם מקטעים מדודים תקינים.",
    low_pair_coverage: "שיעור המקטעים המדודים נמוך מ-30% מהנסיעות המאומתות.",
    too_few_duration_samples: "פחות מ-20 מדידות משך נסיעה תקינות.",
    too_few_duration_days: "פחות מ-4 ימים עם מדידות משך נסיעה.",
    missing_service: "אחד הקווים לא פעל בתאריך זה.",
    incomplete_coverage: "כיסוי תצפיות חלקי באחד הקווים בתאריך זה.",
  },
  en: {
    too_few_dates: "Fewer than 4 shared dates had usable data for both lines.",
    too_few_destination_samples: "Fewer than 20 valid destination observations.",
    too_few_wet_dates: "Too few wet dates had usable data on both lines.",
    too_few_dry_dates: "Too few dry dates had usable data on both lines.",
    weather_unavailable: "Weather observations are unavailable for this period.",
    no_history: "No scheduled rides were found for this selection.",
    single_option: "Only one direct line serves these stops in this order.",
    ambiguous_variant: "Line key matches multiple variants; confirm operator or direction.",
    ambiguous_loop: "Loop rides with repeated stops require disambiguation.",
    multiple_variants: "More than two direct lines qualify; select two to compare.",
    too_few_planned: "Fewer than 20 planned rides in the shared dates.",
    low_destination_coverage: "Destination observation coverage is below 30% of matched rides.",
    too_few_paired_samples: "Fewer than 20 valid timed segments (origin and destination).",
    too_few_pair_dates: "Fewer than 4 dates with valid timed segments.",
    low_pair_coverage: "Timed segment coverage is below 30% of matched rides.",
    too_few_duration_samples: "Fewer than 20 valid trip duration samples.",
    too_few_duration_days: "Fewer than 4 days with valid trip durations.",
    missing_service: "One of the lines did not operate on this date.",
    incomplete_coverage: "Stop observation coverage was incomplete on this date.",
  },
};

/**
 * Translate a server reason code with a guaranteed safe fallback for unfamiliar codes.
 */
export function translateReasonCode(code: string, locale: Locale): string {
  const known = REASON_LABELS[locale][code];
  if (known) {
    return known;
  }
  const readable = code.replace(/_/g, " ").trim();
  if (locale === "he") {
    return readable ? `מגבלת נתונים נוספת (${readable})` : "מגבלת נתונים נוספת";
  }
  return readable ? `Additional data limitation (${readable})` : "Additional data limitation";
}

const WARNING_LABELS: Record<Locale, Record<string, string>> = {
  he: {
    stale_history: "נתוני ההיסטוריה ישנים יחסית להיום ואינם מעידים על שינויים מהימים האחרונים.",
    ambiguous_loop_excluded: "נסיעות סיבוביות לא חד-משמעיות הוחרגו מהחישוב.",
  },
  en: {
    stale_history: "Loaded history is stale relative to today and may not reflect recent changes.",
    ambiguous_loop_excluded: "Ambiguous loop-route occurrences were excluded from the calculation.",
  },
};

export function translateWarningCode(code: string, locale: Locale): string {
  const known = WARNING_LABELS[locale][code];
  if (known) {
    return known;
  }
  const readable = code.replace(/_/g, " ").trim();
  return locale === "he" ? `התראה (${readable})` : `Notice (${readable})`;
}

const VALIDATION_ERROR_LABELS: Record<Locale, Record<string, string>> = {
  he: {
    equal_stops: "תחנת העלייה ותחנת הירידה חייבות להיות שונות.",
    duplicate_line_keys: "יש לבחור שני קווים שונים להשוואה.",
    invalid_line_keys: "נדרשים בדיוק שני קווים תקינים להשוואה.",
    missing_line_keys: "יש לבחור שני קווים לפני ההשוואה.",
    reversed_date_range: "תאריך ההתחלה אינו יכול להיות מאוחר מתאריך הסיום.",
    incomplete_date_range: "יש להזין גם תאריך התחלה וגם תאריך סיום, או להשאיר את שניהם ריקים.",
    date_range_too_large: "טווח התאריכים אינו יכול לעלות על 84 ימים.",
    future_or_incomplete_date: "תאריך הסיום חייב להיות יום שירות שהסתיים לפני היום.",
    invalid_date: "פורמט תאריך לא תקין.",
    invalid_weekday: "יום שבוע לא תקין.",
    invalid_board_hour: "שעת העלייה חייבת להיות בין 0 ל-23.",
    invalid_day_offset: "היסט יום שירות חייב להיות 0 או 1.",
    invalid_preference: "העדפת השוואה לא תקינה.",
    invalid_weather: "סינון מזג אוויר לא תקין.",
    invalid_origin: "יש לבחור תחנת עלייה תקינה.",
    invalid_destination: "יש לבחור תחנת ירידה תקינה.",
    invalid_operator_key: "מזהה מפעיל לא תקין.",
  },
  en: {
    equal_stops: "Origin and destination stops must be different.",
    duplicate_line_keys: "Select two distinct lines to compare.",
    invalid_line_keys: "Select exactly two valid lines to compare.",
    missing_line_keys: "Select two lines before comparing.",
    reversed_date_range: "Start date cannot be after end date.",
    incomplete_date_range: "Provide both start and end dates, or leave both empty.",
    date_range_too_large: "Date range cannot exceed 84 calendar days.",
    future_or_incomplete_date: "End date must be a completed service day before today.",
    invalid_date: "Invalid date format.",
    invalid_weekday: "Invalid weekday selection.",
    invalid_board_hour: "Boarding hour must be between 0 and 23.",
    invalid_day_offset: "Service-day offset must be 0 or 1.",
    invalid_preference: "Invalid preference selection.",
    invalid_weather: "Invalid weather filter.",
    invalid_origin: "Select a valid origin stop.",
    invalid_destination: "Select a valid destination stop.",
    invalid_operator_key: "Invalid operator selection.",
  },
};

export function translateValidationError(code: string, fallbackDetail: string, locale: Locale): string {
  return VALIDATION_ERROR_LABELS[locale][code] ?? (fallbackDetail || getStrings(locale).errorGenericBody);
}

/**
 * Format server-computed reliability score safely.
 * CRITICAL: `null`/`undefined` MUST display "Too few observations" (never coerced to 0),
 * while a measured `0` MUST display as "0/100".
 */
export function formatScore(score: number | null | undefined, locale: Locale): string {
  if (score === null || score === undefined) {
    return getStrings(locale).tooFewObservations;
  }
  return `${score}/100`;
}

/**
 * Format a server-provided duration in minutes safely without coercing null to 0.
 */
export function formatMinutes(minutes: number | null | undefined, locale: Locale): string {
  if (minutes === null || minutes === undefined) {
    return "—";
  }
  const formatted = Number.isInteger(minutes) ? String(minutes) : minutes.toFixed(1);
  return locale === "he" ? `${formatted} דק'` : `${formatted} min`;
}

/**
 * Format a server-provided percentage value safely (never computes division in TS).
 */
export function formatPercent(pct: number | null | undefined): string {
  if (pct === null || pct === undefined) {
    return "—";
  }
  return `${pct}%`;
}

export function formatHourWindow(boardHour: number, dayOffset: 0 | 1, locale: Locale): string {
  const padded = String(boardHour).padStart(2, "0");
  const range = `${padded}:00–${padded}:59`;
  // Keep the boarding window in chronological order within a Hebrew sentence.
  const windowStr = locale === "he" ? `\u2066${range}\u2069` : range;
  const tzLabel = getStrings(locale).israelTimeShort;
  if (dayOffset === 1) {
    return locale === "he"
      ? `${windowStr} · אחרי חצות (+1) · ${tzLabel}`
      : `${windowStr} · after midnight (+1) · ${tzLabel}`;
  }
  return `${windowStr} · ${tzLabel}`;
}

export function getLineLabel(alt: Pick<AlternativeResult, "line_number" | "line_key">): string {
  return alt.line_number ? alt.line_number : String(alt.line_key);
}

export function formatRecommendationHeadline(
  winnerLabel: string,
  preference: Preference,
  locale: Locale
): string {
  if (locale === "he") {
    return preference === "reliable"
      ? `לאמינות מרבית, קחו את קו ${winnerLabel}`
      : `קחו את קו ${winnerLabel} למהירות אופיינית`;
  }
  return preference === "reliable"
    ? `Take ${winnerLabel} for reliability`
    : `Take ${winnerLabel} for a faster typical trip`;
}

export function formatTradeoff(
  tradeoff: TradeoffInfo | null | undefined,
  lineLabelByKey: Record<number, string>,
  locale: Locale
): string | null {
  if (!tradeoff) {
    return null;
  }
  const label = lineLabelByKey[tradeoff.line_key] ?? String(tradeoff.line_key);
  if (tradeoff.code === "faster_typical") {
    return locale === "he"
      ? `קו ${label} חוסך בדרך כלל כ-${tradeoff.minutes} דקות.`
      : `${label} usually saves ${tradeoff.minutes} minutes.`;
  }
  if (tradeoff.code === "more_consistent") {
    return locale === "he"
      ? `ציון האמינות של קו ${label} גבוה ב־${tradeoff.points} נקודות.`
      : `${label} has a reliability score ${tradeoff.points} points higher.`;
  }
  return null;
}

export function formatP90Advantage(
  p90Advantage: P90AdvantageInfo | null | undefined,
  alternatives: AlternativeResult[],
  locale: Locale
): string | null {
  if (!p90Advantage) return null;
  const shorter = alternatives.find(a => a.line_key === p90Advantage.line_key);
  const other = alternatives.find(a => a.line_key !== p90Advantage.line_key);
  if (shorter?.p90_min == null || other?.p90_min == null) return null;
  const first = formatMinutes(shorter.p90_min, locale);
  const second = formatMinutes(other.p90_min, locale);
  return locale === "he"
    ? `כ־9 מתוך 10 נסיעות בקו ${getLineLabel(shorter)} ארכו עד ${first}, לעומת ${second} בקו ${getLineLabel(other)}.`
    : `About 9 in 10 trips took ${first} or less on line ${getLineLabel(shorter)}, compared with ${second} on line ${getLineLabel(other)}.`;
}

export function formatDurationLimit(minutes: number | null | undefined, locale: Locale): string {
  if (minutes == null) return "—";
  return `${locale === "he" ? "עד" : "Up to"} ${formatMinutes(minutes, locale)}`;
}

export function explainDurations(alt: AlternativeResult, locale: Locale): string | null {
  if (alt.p50_min == null || alt.p90_min == null) return null;
  const line = getLineLabel(alt);
  const typical = formatMinutes(alt.p50_min, locale);
  const longer = formatMinutes(alt.p90_min, locale);
  return locale === "he"
    ? `בקו ${line}, מחצית מהנסיעות ארכו עד ${typical} (P50). כ־9 מתוך 10 נסיעות ארכו עד ${longer} (P90).`
    : `On line ${line}, half of trips took ${typical} or less (P50). About 9 in 10 took ${longer} or less (P90).`;
}

export function formatWeatherAttribution(
  attribution: WeatherAttribution | null | undefined,
  locale: Locale
): string {
  if (!attribution) {
    return getStrings(locale).weatherAttributionDefault;
  }
  if (locale === "he") {
    return `מקור נתוני מזג האוויר: ${attribution.provider} (${attribution.license}). משקעים שעתיים מסווגים ליבש (< 0.1 מ"מ) ולגשום (>= 0.1 מ"מ).`;
  }
  return `Weather data: ${attribution.provider} (${attribution.license}). ${attribution.note}`;
}
