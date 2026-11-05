/**
 * PredictaX's chart grammar: actuals are a solid line; where the forecast takes over, the line shifts from blue to green
 * as it looks ahead. Blue to green always means "the future".
 */
export const FORECAST_GRADIENT_ID = "px-forecast-gradient";

/** Put inside a Recharts chart. Objects with `stroke="url(#px-forecast-gradient)"` pick it up. */
export function ForecastGradient() {
  return (
    <defs>
      <linearGradient id={FORECAST_GRADIENT_ID} x1="0" y1="0" x2="1" y2="0">
        <stop offset="0%" stopColor="var(--brand-from)" />
        <stop offset="100%" stopColor="var(--brand-to)" />
      </linearGradient>
    </defs>
  );
}

export const FORECAST_STROKE = `url(#${FORECAST_GRADIENT_ID})`;
