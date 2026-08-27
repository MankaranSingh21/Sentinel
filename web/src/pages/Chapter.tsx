import { useParams } from "react-router-dom";
import { CHAPTERS, chapterBySlug } from "../data/report";
import Crumb from "../components/Crumb";
import Pager from "../components/Pager";
import { CHAPTER_BODIES } from "./chapters";
import NotFound from "./NotFound";

export default function Chapter() {
  const { slug } = useParams();
  const chapter = chapterBySlug(slug);
  const Body = slug ? CHAPTER_BODIES[slug] : undefined;
  if (!chapter || !Body) return <NotFound />;

  const i = CHAPTERS.indexOf(chapter);
  const prev = CHAPTERS[i - 1];
  const next = CHAPTERS[i + 1];

  return (
    <>
      <Crumb
        parts={[
          { t: "Overview", to: "/" },
          { t: "Analysis", to: "/analysis" },
          { t: `Chapter ${chapter.n}` },
        ]}
      />
      <h1>{chapter.title}</h1>
      <Body />
      <Pager
        prev={
          prev
            ? { to: `/analysis/${prev.slug}`, title: prev.title }
            : { to: "/analysis", title: "All chapters" }
        }
        next={
          next
            ? { to: `/analysis/${next.slug}`, title: next.title }
            : { to: "/method", title: "Method & sources" }
        }
      />
    </>
  );
}
