import { Controller, Get } from '@nestjs/common';

@Controller()
export class Api {
  @Get()
  home() {
    return { service: 'node-api', environment: process.env.APP_ENV ?? 'local' };
  }

  @Get(['healthz', 'readyz'])
  probe() {
    return 'ok';
  }

  @Get('version')
  version() {
    return process.env.APP_REVISION ?? 'local';
  }
}
