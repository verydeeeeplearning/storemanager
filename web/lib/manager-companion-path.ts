export type CompanionArea={left:number;right:number;top:number;bottom:number;size:number};
export type CompanionPoint={x:number;y:number};
export type CompanionObstacle={left:number;right:number;top:number;bottom:number};
// Controls and marked text the companion must not cover. Status badges carry the store state, so they stay readable (webapp-upgrade F11).
export const COMPANION_OBSTACLE_SELECTOR='button,a,input,textarea,select,summary,[role="button"],[contenteditable="true"],[data-companion-obstacle],.state-badge';
const distance=(a:CompanionPoint,b:CompanionPoint)=>Math.hypot(a.x-b.x,a.y-b.y);
export function journeyOffsets(points:readonly CompanionPoint[],duration:number,leadMs:number){
  const lengths=[0];
  for(let i=1;i<points.length;i++)lengths.push(lengths[i-1]+distance(points[i-1],points[i]));
  const total=lengths.at(-1)!,lead=duration>0?Math.max(0,Math.min(1,leadMs/duration)):1;
  // Normalise before interpolation; multiplying milliseconds first can put the endpoint above 1.
  return lengths.map((length,i)=>i===points.length-1?1:lead+(1-lead)*(total?length/total:i/Math.max(1,points.length-1)));
}
const clamp=(area:CompanionArea,p:CompanionPoint)=>({x:Math.max(area.left,Math.min(area.right,p.x)),y:Math.max(area.top,Math.min(area.bottom,p.y))});
export function clearPosition(area:CompanionArea,obstacles:readonly CompanionObstacle[],p:CompanionPoint){
  return p.x>=area.left&&p.x<=area.right&&p.y>=area.top&&p.y<=area.bottom
    &&!obstacles.some(r=>p.x<r.right&&p.x+area.size>r.left&&p.y<r.bottom&&p.y+area.size>r.top);
}
export function clearSegment(area:CompanionArea,obstacles:readonly CompanionObstacle[],a:CompanionPoint,b:CompanionPoint){
  if(!clearPosition(area,obstacles,a)||!clearPosition(area,obstacles,b))return false;
  return !obstacles.some(r=>{
    // Expand by the entire character footprint, then intersect the straight anchor path.
    let enter=0,leave=1;
    for(const [origin,delta,low,high] of [[a.x,b.x-a.x,r.left-area.size+.001,r.right-.001],[a.y,b.y-a.y,r.top-area.size+.001,r.bottom-.001]]){
      if(Math.abs(delta)<.0001){if(origin<=low||origin>=high)return false;continue;}
      const p=(low-origin)/delta,q=(high-origin)/delta;
      enter=Math.max(enter,Math.min(p,q));leave=Math.min(leave,Math.max(p,q));
      if(enter>leave)return false;
    }
    return enter<=leave;
  });
}
function corners(area:CompanionArea,obstacles:readonly CompanionObstacle[]){
  return [{x:area.left,y:area.top},{x:area.right,y:area.top},{x:area.left,y:area.bottom},{x:area.right,y:area.bottom},
    ...obstacles.flatMap(r=>[r.left-area.size-1,r.right+1].flatMap(x=>[r.top-area.size-1,r.bottom+1].map(y=>({x,y}))))];
}
export function nearestSpot(area:CompanionArea,obstacles:readonly CompanionObstacle[],preferred:CompanionPoint):CompanionPoint|null{
  if(area.right<area.left||area.bottom<area.top)return null;
  const wanted=clamp(area,preferred);if(clearPosition(area,obstacles,wanted))return wanted;
  const candidates=[...corners(area,obstacles),...obstacles.flatMap(r=>[
    {x:r.left-area.size-1,y:wanted.y},{x:r.right+1,y:wanted.y},
    {x:wanted.x,y:r.top-area.size-1},{x:wanted.x,y:r.bottom+1},
  ])].map(p=>clamp(area,p)).sort((a,b)=>distance(a,wanted)-distance(b,wanted));
  return candidates.find(p=>clearPosition(area,obstacles,p))??null;
}
/** Visibility graph of free rectangle corners; no grid snapping or path through controls. */
export function findJourney(area:CompanionArea,obstacles:readonly CompanionObstacle[],from:CompanionPoint,to:CompanionPoint):CompanionPoint[]|null{
  if(clearSegment(area,obstacles,from,to))return [from,to];
  if(!clearPosition(area,obstacles,from)||!clearPosition(area,obstacles,to))return null;
  const points=[from,to,...corners(area,obstacles).filter(p=>clearPosition(area,obstacles,p))];
  const costs=points.map(()=>Infinity),previous=points.map(()=>-1),closed=new Set<number>();costs[0]=0;
  for(let step=0;step<points.length;step++){
    let current=-1,best=Infinity;
    for(let i=0;i<points.length;i++){
      const score=costs[i]+distance(points[i],to);
      if(!closed.has(i)&&score<best){best=score;current=i;}
    }
    if(current<0)return null;
    if(current===1){const path:CompanionPoint[]=[];for(let i=1;i>=0;i=previous[i])path.unshift(points[i]);return path;}
    closed.add(current);
    for(let i=0;i<points.length;i++){
      if(closed.has(i))continue;
      const next=costs[current]+distance(points[current],points[i]);
      if(next<costs[i]&&clearSegment(area,obstacles,points[current],points[i])){costs[i]=next;previous[i]=current;}
    }
  }
  return null;
}
