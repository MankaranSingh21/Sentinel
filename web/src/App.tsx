import { useEffect } from "react";
import { BrowserRouter, Routes, Route, useLocation } from "react-router-dom";
import Nav from "./components/Nav";
import Footer from "./components/Footer";
import Home from "./pages/Home";
import Clips from "./pages/Clips";
import ClipDetail from "./pages/ClipDetail";
import Analysis from "./pages/Analysis";
import Chapter from "./pages/Chapter";
import Method from "./pages/Method";
import NotFound from "./pages/NotFound";

/** Router keeps scroll position between pages otherwise, which lands you
 *  halfway down a document you have not read yet. */
function ScrollToTop() {
  const { pathname } = useLocation();
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [pathname]);
  return null;
}

export default function App() {
  return (
    <BrowserRouter>
      <ScrollToTop />
      <Nav />
      <main>
        <div className="wrap">
          <Routes>
            <Route path="/" element={<Home />} />
            <Route path="/clips" element={<Clips />} />
            <Route path="/clips/:key" element={<ClipDetail />} />
            <Route path="/analysis" element={<Analysis />} />
            <Route path="/analysis/:slug" element={<Chapter />} />
            <Route path="/method" element={<Method />} />
            <Route path="*" element={<NotFound />} />
          </Routes>
        </div>
      </main>
      <Footer />
    </BrowserRouter>
  );
}
