import { useEffect, useState } from "react";
import { Route, Switch } from "wouter";
import { Ambient } from "./components/Ambient";
import { DotGrid } from "./components/DotGrid";
import { PastCalls } from "./components/PastCalls";
import { Home } from "./pages/Home";
import { Search } from "./pages/Search";

export default function App() {
  const [menu, setMenu] = useState(false);

  useEffect(() => {
    const open = () => setMenu(true);
    addEventListener("boliboli:menu", open);
    return () => removeEventListener("boliboli:menu", open);
  }, []);

  return (
    <>
      <Ambient />
      <DotGrid />
      {/* On wide screens the page makes room for the past calls column. */}
      <div className="lg:pr-80">
        <Switch>
          <Route path="/" component={Home} />
          <Route path="/s/:id">{(params) => <Search key={params.id} id={params.id} />}</Route>
          <Route>
            <Home />
          </Route>
        </Switch>
      </div>
      <PastCalls open={menu} onClose={() => setMenu(false)} />
    </>
  );
}
