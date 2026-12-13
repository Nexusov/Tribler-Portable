import Cookies from "js-cookie";

// Set up the local session before the router and event stream start.
const [route, query] = location.hash.split("?", 2);
const params = new URLSearchParams(query);
const key = params.get("key");

if (key) {
    Cookies.set("api_key", key, {sameSite: "strict"});
    params.delete("key");
    history.replaceState(history.state, "", route + (params.size ? "?" + params.toString() : ""));
}
