-- P71-F024: 서울 영업일 시작 시각은 매장 설정으로 저장합니다.
-- 기존 정산 행에는 각 행이 기록한 cutoff_hour를 유지합니다.
ALTER TABLE public.stores ADD COLUMN business_day_cutoff_hour smallint NOT NULL DEFAULT 0
  CHECK (business_day_cutoff_hour BETWEEN 0 AND 11);
GRANT UPDATE (business_day_cutoff_hour) ON public.stores TO app;
