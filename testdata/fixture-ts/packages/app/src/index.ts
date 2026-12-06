import { helper } from './util.ts';
import { usesDir } from './uses_dir.ts';
import { dup1 } from './dup_a.ts';
import { dup1 as dupB } from './dup_b.ts';
import { contract } from './generated/gen_contract.ts';
import { core } from '@tsfix/core';
export const app = helper + usesDir + dup1 + dupB + contract + core;
