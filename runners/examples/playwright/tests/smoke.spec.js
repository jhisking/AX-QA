const { test, expect } = require('@playwright/test');

test('메인 화면이 열린다', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveTitle(/.+/);
});
