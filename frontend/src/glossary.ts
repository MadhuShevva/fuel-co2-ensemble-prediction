// Plain-language meanings shown on hover and focus. Keep each under two sentences.
export const GLOSSARY: Record<string, string> = {
  "CO₂": "Carbon dioxide, the main greenhouse gas a petrol or diesel engine puts out. We estimate how many grams leave the exhaust each second.",
  "5-second forecast": "Our estimate of the emission rate five seconds from now, made from what the car is doing at this moment.",
  "stays as now": "A simple comparison: assume the next five seconds look exactly like the present one. A good forecast should beat this.",
  "SHAP": "A method that splits one estimate into pieces, one per signal, showing how much each pushed the number up or down.",
  "LIME": "A second, independent way of explaining one moment. If it agrees with SHAP we trust the explanation more.",
  "R²": "How much of the ups and downs the model follows, from 0 (nothing) to 1 (everything). It is measured on trips the model never saw.",
  "p90": "The rate that was exceeded only 10 % of the time. It describes the busy part of a trip, not the average.",
  "g/km": "Grams of CO₂ per kilometre driven, the usual way to compare cars and trips.",
  "vehicle class": "Class I is a car up to a family size (ICEV = ordinary engine, HEV = hybrid). Class II is a larger vehicle.",
  "OBD": "The diagnostic socket under the dashboard. A small reader plugged into it can record speed, engine revs and air flow.",
};
