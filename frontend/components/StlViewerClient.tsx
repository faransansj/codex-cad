"use client";

import dynamic from "next/dynamic";
import ClientErrorBoundary from "./ClientErrorBoundary";

type ViewerPart = {
  id: string;
  label: string;
  stlUrl: string;
  stepUrl?: string;
  kind?: "full" | "part";
  color?: string;
};

type StlViewerClientProps = {
  url?: string;
  parts?: ViewerPart[];
};

const StlViewer = dynamic(() => import("./StlViewer"), {
  ssr: false,
  loading: () => <div className="viewer-fallback">Loading 3D viewer...</div>,
});

export default function StlViewerClient(props: StlViewerClientProps) {
  return (
    <ClientErrorBoundary
      fallbackTitle="3D viewer error"
      fallbackMessage="3D viewer could not be loaded in this browser."
    >
      <StlViewer {...props} />
    </ClientErrorBoundary>
  );
}
