import {expect,it} from 'vitest';
import {motionPreference} from './manager-motion-preference';
it('migrates old reduced preferences and rejects unknown stored values',()=>{
  expect(motionPreference('true')).toBe('reduced');expect(motionPreference('false')).toBe('lively');
  expect(motionPreference('calm')).toBe('calm');expect(motionPreference(null)).toBe('lively');expect(motionPreference('unknown')).toBe('lively');
});
