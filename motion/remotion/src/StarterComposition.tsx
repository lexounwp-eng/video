import type { FC } from "react";
import {
  AbsoluteFill,
  Easing,
  interpolate,
  useCurrentFrame,
} from "remotion";

export const StarterComposition: FC = () => {
  const frame = useCurrentFrame();
  const reveal = interpolate(frame, [0, 24], [0, 1], {
    easing: Easing.out(Easing.cubic),
    extrapolateRight: "clamp",
  });
  const drift = interpolate(frame, [0, 250], [0, 34], {
    extrapolateRight: "clamp",
  });

  return (
    <AbsoluteFill
      style={{
        overflow: "hidden",
        justifyContent: "center",
        background: "linear-gradient(115deg, #151b23 0%, #202b36 58%, #303b45 100%)",
        color: "#f4f6f7",
        fontFamily: "Arial, sans-serif",
      }}
    >
      <div
        style={{
          position: "absolute",
          left: 0,
          top: 0,
          width: 8,
          height: "100%",
          background: "#a9b8c5",
          transform: `scaleY(${reveal})`,
          transformOrigin: "top",
        }}
      />
      <div
        style={{
          position: "absolute",
          right: -180 + drift,
          top: -260,
          width: 900,
          height: 900,
          border: "1px solid rgba(220,232,240,0.12)",
          borderRadius: "50%",
          opacity: reveal,
        }}
      />
      <div style={{ paddingLeft: 150, opacity: reveal, transform: `translateY(${(1 - reveal) * 24}px)` }}>
        <div style={{ fontSize: 24, letterSpacing: 8, color: "#b9c7d1", marginBottom: 28 }}>
          VIDEO PRODUCTION WORKSPACE
        </div>
        <div style={{ fontSize: 92, fontWeight: 700, letterSpacing: -3 }}>
          EDIT WITH INTENT
        </div>
        <div style={{ width: 520, height: 2, background: "rgba(235,241,245,0.5)", marginTop: 34 }} />
      </div>
    </AbsoluteFill>
  );
};
