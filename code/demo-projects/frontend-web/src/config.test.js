import { expect, test } from 'vitest';
import { parseConfig } from './config.js';
test('allow known deployment environments only', () => {
  expect(parseConfig({environment: 'stg'})).toBe('stg');
  expect(() => parseConfig({environment: 'test'})).toThrow();
});
