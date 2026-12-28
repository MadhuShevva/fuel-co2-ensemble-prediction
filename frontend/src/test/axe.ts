import { axe } from "vitest-axe";
// Structure and naming rules run here (jsdom has no layout, so colour contrast is checked in a real browser by e2e/a11y.spec.ts).
export async function serious(container: HTMLElement) {
  const r = await axe(container, { rules: { "color-contrast": { enabled: false }, region: { enabled: false } } });
  return r.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => `${v.id}: ${v.help} (${v.nodes.length})`);
}
