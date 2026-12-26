import { Api } from '../src/controller';

test('runtime settings', () => {
  const api = new Api();
  process.env.APP_ENV = 'stg';
  process.env.APP_REVISION = 'test';
  expect(api.home()).toEqual({ service: 'node-api', environment: 'stg' });
  expect(api.version()).toBe('test');
  expect(api.probe()).toBe('ok');
});
