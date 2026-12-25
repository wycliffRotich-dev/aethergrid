import { COPY } from "./copy";

export function Hero() {
  return (
    <>
      <h1 className="text-center text-4xl font-bold leading-tight tracking-tight lg:text-5xl">
        <span className="block text-slate-100">{COPY.headlineLead}</span>
        <span className="block bg-gradient-to-r from-sky-400 to-violet-500 bg-clip-text text-transparent">
          {COPY.headlineEnd}
        </span>
      </h1>
      <p className="mx-auto max-w-3xl text-center text-lg text-slate-200">{COPY.plain}</p>
    </>
  );
}
