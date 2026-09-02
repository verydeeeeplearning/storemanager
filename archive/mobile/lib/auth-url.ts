export function parseAuthUrl(input: string) {
  const url = new URL(input, 'https://phony.example');
  const errorCode = url.searchParams.get('errorCode');
  const params = Object.fromEntries(url.searchParams);
  new URLSearchParams(url.hash.slice(1)).forEach((value, key) => { params[key] = value; });
  return { errorCode, accessToken: params.access_token ?? '', refreshToken: params.refresh_token ?? '' };
}
