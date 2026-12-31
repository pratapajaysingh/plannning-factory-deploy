import { create } from "zustand";
import { persist } from "zustand/middleware";

interface Prefs {
  sound: boolean;
  /** null means: decide from the screen width. */
  list: boolean | null;
  toggleSound: () => void;
  setList: (list: boolean) => void;
}

export const usePrefs = create<Prefs>()(
  persist(
    (set) => ({
      sound: false,
      list: null,
      toggleSound: () => set((s) => ({ sound: !s.sound })),
      setList: (list) => set({ list }),
    }),
    { name: "planning-factory" },
  ),
);
