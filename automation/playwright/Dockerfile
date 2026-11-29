# Sandbox image for AI QA Studio: runs reviewed Playwright scripts and the Playwright MCP explore agent.
# Build: podman build -t aiqa-playwright-runner:1.65.1 automation/playwright   (or docker build)
FROM mcr.microsoft.com/playwright:v1.65.1-noble

WORKDIR /runner
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts \
 # @playwright/mcp pins its own Playwright build with its own Chromium revision. Install each browser through
 # the package that uses it, so the installer registers both and does not clean either one up.
 && node node_modules/@playwright/mcp/cli.js install-browser chrome-for-testing \
 && node node_modules/@playwright/test/node_modules/playwright/cli.js install chromium \
 && npm cache clean --force
COPY playwright.config.ts tsconfig.json run-tests.sh ./
COPY fixtures ./fixtures
RUN mkdir -p /runner/work && chown pwuser:pwuser /runner/work

USER pwuser
ENV CI=true NODE_ENV=test
CMD ["sh", "/runner/run-tests.sh"]
