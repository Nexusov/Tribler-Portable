import {createContext} from "react";
import type {TunnelStats} from "@/models/statistics.model";

export const TunnelContext = createContext<TunnelStats | undefined>(undefined);
