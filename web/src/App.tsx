import { useEffect, useState } from "react";
import { Route, Switch } from "wouter";
import { Ambient } from "./components/Ambient";
import { DotGrid } from "./components/DotGrid";
import { KeysDialog } from "./components/KeysDialog";
import { PastCalls } from "./components/PastCalls";
import { warmTicket } from "./lib/api";
import { Home } from "./pages/Home";
import { Thread } from "./pages/Thread";

export default function App() {
  const [menu, setMenu] = useState(false);

  useEffect(warmTicket, []);

  useEffect(() => {
    const open = () => setMenu(true);
    addEventListener("boliboli:menu", open);
    return () => removeEventListener("boliboli:menu", open);
  }, []);

  return (
    <>
      <Ambient />
      <DotGrid />
      {/* On wide screens the page makes room for the past chats column. */}
      <div className="lg:pr-80">
        <Switch>
          <Route path="/" component={Home} />
          <Route path="/t/:id">{(params) => <Thread key={params.id} id={params.id} />}</Route>
          <Route>
            <Home />
          </Route>
        </Switch>
      </div>
      <PastCalls open={menu} onClose={() => setMenu(false)} />
      <KeysDialog />
    </>
  );
}
