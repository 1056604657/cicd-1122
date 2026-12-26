export default {
  test: { coverage: { include: ['src/config.js'], reporter: ['text', 'lcov'], thresholds: { lines: 90 } } }
};
