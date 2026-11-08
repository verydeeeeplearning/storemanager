import { expect, type Page } from '@playwright/test';

/** Shared browser checks for the workflow studio fixture specs. */
export async function noHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(0);
}

/** Text in the new sections must meet WCAG AA 4.5:1 against its effective background. */
export async function contrastFailures(page: Page, selector: string) {
  return page.evaluate((root) => {
    const parse = (value: string) => (value.match(/[\d.]+/g) ?? []).map(Number);
    const luminance = ([r, g, b]: number[]) => [r, g, b].map((c) => { const v = c / 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; })
      .reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
    const background = (element: Element | null): number[] => {
      for (let node = element; node; node = node.parentElement) {
        const rgba = parse(getComputedStyle(node).backgroundColor);
        if (rgba.length >= 3 && (rgba[3] ?? 1) > 0) return rgba.slice(0, 3);
      }
      return [255, 255, 255];
    };
    const failures: string[] = [];
    for (const section of document.querySelectorAll(root)) {
      for (const element of section.querySelectorAll('*')) {
        const own = [...element.childNodes].some((child) => child.nodeType === Node.TEXT_NODE && child.textContent?.trim());
        if (!own) continue;
        const style = getComputedStyle(element);
        if (style.visibility === 'hidden' || style.display === 'none') continue;
        const fg = luminance(parse(style.color)); const bg = luminance(background(element));
        const ratio = (Math.max(fg, bg) + 0.05) / (Math.min(fg, bg) + 0.05);
        if (ratio < 4.5) failures.push(`${element.textContent?.trim().slice(0, 30)}: ${ratio.toFixed(2)}`);
      }
    }
    return failures;
  }, selector);
}
