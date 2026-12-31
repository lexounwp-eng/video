import type { FC } from "react";
import { Composition } from "remotion";
import { StarterComposition } from "./StarterComposition";

export const RemotionRoot: FC = () => (
  <Composition
    id="Starter"
    component={StarterComposition}
    durationInFrames={250}
    fps={50}
    width={1920}
    height={1080}
  />
);
