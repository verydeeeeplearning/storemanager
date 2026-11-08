import {notFound} from 'next/navigation';
import {ManagerMotionLab} from '@/components/ManagerMotionLab';

export default function Page(){
  if(process.env.NODE_ENV==='production')notFound();
  return <ManagerMotionLab/>;
}
