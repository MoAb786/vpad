import { test, expect } from '@playwright/test';

test('login page renders with email input', async ({ page }) => {
  await page.goto('/auth/login');
  await expect(page.locator('#email-input')).toBeVisible();
  await expect(page.locator('#magic-link-btn')).toBeVisible();
});

test('dashboard renders with title and shortcuts', async ({ page }) => {
  await page.goto('/');
  await expect(page).toHaveTitle(/Vpad/);
  await expect(page.getByText('Ctrl + Space')).toBeVisible();
});

test('history and notes pages load', async ({ page }) => {
  await page.goto('/history');
  await expect(page.locator('#search-input')).toBeVisible();

  await page.goto('/notes');
  await expect(page.locator('#new-note-btn')).toBeVisible();
});
