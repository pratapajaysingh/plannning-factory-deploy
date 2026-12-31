import { IntakeForm } from "@/components/IntakeForm";
import { MapPicture } from "@/components/map/MapPicture";
import { ProjectList, ProjectsLink } from "@/components/ProjectList";

export default function Home() {
  return (
    <main>
      <div className="relative mx-auto flex max-w-[120rem] flex-col px-5 pb-10 sm:px-8 min-[1200px]:min-h-dvh min-[1200px]:px-14 min-[1200px]:pb-12">
        <header className="flex h-20 shrink-0 items-center justify-between">
          <p className="text-lg font-semibold tracking-[-0.01em]">Planning Factory</p>
          <ProjectsLink />
        </header>
        <h1 className="relative z-10 pt-6 text-[clamp(2.6rem,5.6vw,6rem)] leading-none font-medium tracking-[-0.045em] min-[1200px]:pt-8">
          <span className="block">Vague request in.</span> <span className="block">Clear work out.</span>
        </h1>
        <MapPicture className="home-map" />
        <IntakeForm />
      </div>
      <ProjectList />
    </main>
  );
}
