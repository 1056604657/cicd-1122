export function parseConfig({ environment }) {
  if (!['stg', 'prd', 'local'].includes(environment)) throw Error('未知环境');
  return environment;
}
