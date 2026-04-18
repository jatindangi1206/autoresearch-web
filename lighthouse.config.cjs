// Frozen Lighthouse config for autoresearch-web.
// DO NOT EDIT during the experiment loop — changes here break comparability
// of val_bpb-equivalent scores across experiments.
//
// Matches Lighthouse's default mobile config (Moto G4 class device, Slow 4G).

module.exports = {
  extends: 'lighthouse:default',
  settings: {
    onlyCategories: ['performance'],
    formFactor: 'mobile',
    throttlingMethod: 'simulate',
    throttling: {
      // Lighthouse mobile defaults — pinned explicitly so a future
      // Lighthouse release that changes defaults doesn't silently shift scores.
      rttMs: 150,
      throughputKbps: 1638.4,
      cpuSlowdownMultiplier: 4,
      requestLatencyMs: 0,
      downloadThroughputKbps: 0,
      uploadThroughputKbps: 0,
    },
    screenEmulation: {
      mobile: true,
      width: 375,
      height: 667,
      deviceScaleFactor: 2,
      disabled: false,
    },
    emulatedUserAgent:
      'Mozilla/5.0 (Linux; Android 11; moto g power (2022)) AppleWebKit/537.36 ' +
      '(KHTML, like Gecko) Chrome/120.0.0.0 Mobile Safari/537.36 ' +
      'Chrome-Lighthouse',
    // Disable storage reset between audits inside a single run for speed.
    // Each full experiment still starts fresh (new Chrome instance per run).
    disableStorageReset: false,
    // Keep default audit set so we get LCP/TBT/CLS/FCP/SI breakdown.
    skipAudits: [],
  },
};
