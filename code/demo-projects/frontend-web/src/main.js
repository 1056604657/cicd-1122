import { createApp, h } from 'vue';
import { parseConfig } from './config.js';
import './style.css';

async function read(path) {
  const res = await fetch(path, { cache: 'no-store' });
  if (!res.ok) throw Error(path);
  return res.text();
}

async function start() {
  const [config, version] = await Promise.all([read('/runtime/config.json'), read('/version')]);
  const env = parseConfig(JSON.parse(config));
  createApp({
    render: () => [
      h('small', 'DELIVERY  /  FRONTEND'),
      h('h1', '部署信息'),
      h('p', '当前环境'),
      h('strong', env.toUpperCase()),
      h('p', '构建版本'),
      h('code', version.trim())
    ]
  }).mount('#app');
}
start().catch(() => { document.querySelector('#app').textContent = '部署信息不可用'; });
