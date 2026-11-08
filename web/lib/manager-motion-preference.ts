import type {MotionMode} from './manager-motion-director';
export const MANAGER_MOTION_PREFERENCE='mypaiso.manager.motion';
export function motionPreference(value:string|null):MotionMode{
  if(value==='reduced'||value==='true')return 'reduced';
  return value==='calm'?'calm':'lively';
}
