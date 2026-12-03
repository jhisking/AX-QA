// BASE_URL 은 AX-QA 가 대상 환경(Environment)의 base_url 로 전달한다.
const { defineConfig } = require('@playwright/test');
module.exports = defineConfig({
  testDir: './tests',
  timeout: 30000,
  use: { baseURL: process.env.BASE_URL || 'http://localhost:8080', headless: true, screenshot: 'only-on-failure', trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { browserName: 'chromium' } }],
});
