import {createHashRouter, Await, useRouteError} from "react-router-dom";
import {lazy, Suspense} from "react";
import {SideLayout} from "./components/layouts/SideLayout";
import {
    filterActive,
    filterAll,
    filterCompleted,
    filterDownloading,
    filterInactive,
    filterInactiveUnqueued,
    filterCompletedOrInactive,
} from "./pages/Downloads";
import {handleHTTPError} from "./services/reporting";
import NoMatch from "./pages/NoMatch";
import Dashboard from "./pages/Dashboard";
import Downloads from "./pages/Downloads";
import Search from "./pages/Search";
import Popular from "./pages/Popular";
const GeneralSettings = lazy(() => import("./pages/Settings/General"));
const Connection = lazy(() => import("./pages/Settings/Connection"));
const Bandwidth = lazy(() => import("./pages/Settings/Bandwidth"));
const Seeding = lazy(() => import("./pages/Settings/Seeding"));
const Anonymity = lazy(() => import("./pages/Settings/Anonymity"));
const Debugging = lazy(() => import("./pages/Settings/Debugging"));
const Versions = lazy(() => import("./pages/Settings/Versions"));
const About = lazy(() => import("./pages/Settings/About"));
const GeneralDebug = lazy(() => import("./pages/Debug/General"));
const IPv8 = lazy(() => import("./pages/Debug/IPv8"));
const Tunnels = lazy(() => import("./pages/Debug/Tunnels"));
const DHT = lazy(() => import("./pages/Debug/DHT"));
const Libtorrent = lazy(() => import("./pages/Debug/Libtorrent"));
const Asyncio = lazy(() => import("./pages/Debug/Asyncio"));
const Popularity = lazy(() => import("./pages/Debug/Popularity"));
const Interface = lazy(() => import("./pages/Settings/Interface"));

var raiseUnhandledError: (reason?: any) => void;
const errorPromise = new Promise(function (resolve, reject) {
    raiseUnhandledError = reject;
});

function ErrorBoundary() {
    handleHTTPError(useRouteError() as Error);
    return <div>The GUI crashed beyond repair. Please report the error and refresh the page.</div>;
}

export const router = createHashRouter([
    {
        path: "/",
        element: (
            <div className="flex-1 flex">
                <SideLayout />
                <div className="h-0 hidden invisible">
                    <Suspense>
                        <Await children={[]} resolve={errorPromise}></Await>
                    </Suspense>
                </div>
            </div>
        ),
        errorElement: <ErrorBoundary />,
        children: [
            {
                path: "",
                element: <Dashboard />,
            },
            {
                path: "popular",
                element: <Popular />,
            },
            {
                path: "search",
                element: <Search />,
            },
            {
                path: "downloads/all",
                element: <Downloads statusFilter={filterAll} />,
            },
            {
                path: "downloads/downloading",
                element: <Downloads statusFilter={filterDownloading} />,
            },
            {
                path: "downloads/completedorinactive",
                element: <Downloads statusFilter={filterCompletedOrInactive} />,
            },
            {
                path: "downloads/completed",
                element: <Downloads statusFilter={filterCompleted} />,
            },
            {
                path: "downloads/active",
                element: <Downloads statusFilter={filterActive} />,
            },
            {
                path: "downloads/inactive",
                element: <Downloads statusFilter={filterInactive} />,
            },
            {
                path: "downloads/inactiveunqueued",
                element: <Downloads statusFilter={filterInactiveUnqueued} />,
            },
            {
                path: "settings/general",
                element: <GeneralSettings />,
            },
            {
                path: "settings/connection",
                element: <Connection />,
            },
            {
                path: "settings/bandwidth",
                element: <Bandwidth />,
            },
            {
                path: "settings/seeding",
                element: <Seeding />,
            },
            {
                path: "settings/anonymity",
                element: <Anonymity />,
            },
            {
                path: "settings/debugging",
                element: <Debugging />,
            },
            {
                path: "settings/versions",
                element: <Versions />,
            },
            {
                path: "settings/interface",
                element: <Interface />,
            },
            {
                path: "settings/about",
                element: <About />,
            },
            {
                path: "debug/general",
                element: <GeneralDebug />,
            },
            {
                path: "debug/asyncio",
                element: <Asyncio />,
            },
            {
                path: "debug/ipv8",
                element: <IPv8 />,
            },
            {
                path: "debug/tunnels",
                element: <Tunnels />,
            },
            {
                path: "debug/dht",
                element: <DHT />,
            },
            {
                path: "debug/popularity",
                element: <Popularity />,
            },
            {
                path: "debug/libtorrent",
                element: <Libtorrent />,
            },
        ],
    },
    {
        path: "*",
        element: <NoMatch />,
    },
]);

window.addEventListener("unhandledrejection", (event) => {
    let exc = event.reason;
    raiseUnhandledError(exc as Error);
    event.preventDefault();
});
