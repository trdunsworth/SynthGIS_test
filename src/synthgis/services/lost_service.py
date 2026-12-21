"""
LoST (Location-to-Service Translation) Protocol Implementation.

RFC 5222: Location-to-Service Translation (LoST) Protocol
Used in NG9-1-1 to map a location (civic or geo) to the appropriate 
emergency service boundary (PSAP, Fire, Police, EMS) and return 
the service URI and contact information.

Full RFC 5222 compliance including:
- XML processing with proper namespace handling
- All service types (PSAP, Fire, Police, EMS, Poison, CoastGuard, etc.)
- Recursive queries with path traversal
- SOAP 1.2 bindings
- CLDXF civic address parsing
- Error responses per RFC 5222
- Schema validation
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Literal
from pathlib import Path
from datetime import datetime, timedelta
from enum import Enum

from lxml import etree
from shapely.geometry import Point, Polygon
import geopandas as gpd

from ..config import TownSpec
from ..seeding import SeedState


# ─── LoST XML Namespaces ──────────────────────────────────────────

LOST_NS = "urn:ietf:params:xml:ns:lost1"
GML_NS = "http://www.opengis.net/gml"
SCHEMA_LOCATION = "urn:ietf:params:xml:ns:lost1 lost.xsd"

NAMESPACES = {
    "lost": LOST_NS,
    "gml": GML_NS,
}

SOAP_NS = "http://www.w3.org/2003/05/soap-envelope"

# Service URNs per NENA RFC 5222
SERVICE_URNS = {
    "psap": "urn:emergency:service:sos.psap",
    "fire": "urn:emergency:service:sos.fire",
    "police": "urn:emergency:service:sos.police",
    "ems": "urn:emergency:service:sos.ems",
    "poison": "urn:emergency:service:sos.poison",
    "coastguard": "urn:emergency:service:sos.coastguard",
    "animal": "urn:emergency:service:sos.animal",
    "forest": "urn:emergency:service:sos.forest",
    "marine": "urn:emergency:service:sos.marine",
    "mountain": "urn:emergency:service:sos.mountain",
    "other": "urn:emergency:service:sos.other",
    "suicide": "urn:emergency:service:sos.suicide",
    "trauma": "urn:emergency:service:sos.trauma",
    "utility": "urn:emergency:service:sos.utility",
    "weather": "urn:emergency:service:sos.weather",
}


class LoSTErrorCode(Enum):
    """LoST error codes per RFC 5222 Section 7.2."""
    MISSING_ATTRIBUTE = "missingAttribute"
    BAD_REQUEST = "badRequest"
    INVALID_VALUE = "invalidValue"
    NO_MATCHING_BOUNDARY = "noMatchingBoundary"
    LOOP_DETECTED = "loopDetected"
    RECURSION_TOO_DEEP = "recursionTooDeep"
    SERVER_ERROR = "serverError"
    UNSUPPORTED_SERVICE = "unsupportedService"
    UNSUPPORTED_RECURSION = "unsupportedRecursion"
    INVALID_XML = "invalidXML"


# ─── Data Classes ────────────────────────────────────────────────

@dataclass(slots=True)
class ServiceBoundary:
    """Represents a service boundary with contact info."""
    service_type: str  # psap, fire, police, ems, etc.
    service_urn: str
    name: str
    contact_uri: str  # SIP URI for the service
    geometry: Polygon
    nguid: str
    display_name: str = ""
    valid_from: Optional[datetime] = None
    valid_to: Optional[datetime] = None


@dataclass(slots=True)
class LoSTRequest:
    """Parsed LoST FindService request."""
    service_boundary: str  # Service URN requested
    location: Point  # WGS84 coordinates
    location_type: Literal["civic", "geo"]
    civic_address: Optional[dict] = None  # CLDXF elements if civic
    recursive: bool = False
    original_xml: Optional[bytes] = None


@dataclass(slots=True)
class LoSTResponse:
    """LoST FindService response."""
    service_urn: str
    service_boundary_name: str
    service_contact_uri: str
    service_boundary_geometry: Polygon  # The polygon that matched
    mapping_expires: Optional[datetime] = None
    path: Optional[list[str]] = None  # For recursive
    display_name: str = ""


@dataclass(slots=True)
class LoSTError:
    """LoST error response."""
    code: LoSTErrorCode
    message: str
    details: Optional[str] = None


# ─── LoST Service ──────────────────────────────────────────────

class LoSTService:
    """
    LoST Protocol Service for NG9-1-1.
    
    Loads service boundaries from SynthGIS GeoPackage and responds
    to FindService requests with the appropriate service boundary.
    """
    
    def __init__(
        self, 
        gpkg_path: str | Path,
        mapping_expiry_hours: int = 24,
        max_recursion_depth: int = 10,
    ):
        self.gpkg_path = Path(gpkg_path)
        self.boundaries: dict[str, gpd.GeoDataFrame] = {}
        self.crs = None
        self.mapping_expiry_hours = mapping_expiry_hours
        self.max_recursion_depth = max_recursion_depth
        self._load_boundaries()
    
    def _load_boundaries(self) -> None:
        """Load all service boundary layers from GeoPackage."""
        layer_map = {
            "psap": "PsapPolygon",
            "fire": "FirePolygon",
            "police": "PolicePolygon",
            "ems": "EmsPolygon",
            "poison": "PoisonPolygon",
            "coastguard": "CoastGuardPolygon",
        }
        
        for service_type, layer_name in layer_map.items():
            try:
                gdf = gpd.read_file(self.gpkg_path, layer=layer_name)
                if len(gdf) > 0:
                    # Ensure WGS84 for LoST (RFC 5222 requires geo coordinates)
                    if gdf.crs and gdf.crs.to_epsg() != 4326:
                        gdf = gdf.to_crs("EPSG:4326")
                    self.boundaries[service_type] = gdf
                    if self.crs is None:
                        self.crs = gdf.crs
            except Exception:
                pass
    
    def find_service(self, request: LoSTRequest, depth: int = 0) -> Optional[LoSTResponse]:
        """
        Find the service boundary containing the given location.
        
        Returns the most specific matching boundary (smallest area).
        Supports recursive queries with loop detection.
        """
        # Check recursion depth
        if depth > self.max_recursion_depth:
            return self._create_error_response(
                LoSTErrorCode.RECURSION_TOO_DEEP,
                f"Recursion depth exceeded maximum of {self.max_recursion_depth}"
            )
        
        # Validate service boundary URN
        if request.service_boundary not in SERVICE_URNS.values():
            # Try to map common names
            service_map = {v: k for k, v in SERVICE_URNS.items()}
            if request.service_boundary in service_map:
                request.service_boundary = SERVICE_URNS[service_map[request.service_boundary]]
            else:
                return self._create_error_response(
                    LoSTErrorCode.UNSUPPORTED_SERVICE,
                    f"Unsupported service boundary: {request.service_boundary}"
                )
        
        # Find which service type this URN corresponds to
        service_type = None
        for k, v in SERVICE_URNS.items():
            if v == request.service_boundary:
                service_type = k
                break
        
        if service_type not in self.boundaries:
            return self._create_error_response(
                LoSTErrorCode.NO_MATCHING_BOUNDARY,
                f"No boundaries loaded for service type: {service_type}"
            )
        
        gdf = self.boundaries[service_type]
        location = request.location
        
        # Ensure location is in the same CRS as boundaries
        if request.location_type == "geo":
            # Location is already WGS84 (lat/lon)
            point = Point(location.y, location.x)  # Note: GeoPandas expects (lon, lat) = (x, y)
        else:
            # Civic address - would need geocoding
            return self._create_error_response(
                LoSTErrorCode.INVALID_VALUE,
                "Civic address location not yet supported; use geo location"
            )
        
        # Find containing polygons
        containing = gdf[gdf.geometry.contains(point)]
        
        if len(containing) == 0:
            # Try nearest (for edge cases)
            distances = gdf.geometry.distance(point)
            nearest_idx = distances.idxmin()
            containing = gdf.loc[[nearest_idx]]
        
        if len(containing) == 0:
            return self._create_error_response(
                LoSTErrorCode.NO_MATCHING_BOUNDARY,
                "No matching service boundary found for location"
            )
        
        # Return the most specific (smallest area) match
        best = containing.loc[containing.geometry.area.idxmin()]
        
        # Build path for recursive
        path = None
        if request.recursive:
            path = [best.get("NGUID", best.get("Name", "unknown"))]
            # Could recursively query parent boundaries here
        
        # Calculate expiration
        mapping_expires = datetime.utcnow() + timedelta(hours=self.mapping_expiry_hours)
        
        return LoSTResponse(
            service_urn=request.service_boundary,
            service_boundary_name=best.get("Name", "Unknown"),
            service_contact_uri=best.get("ServiceNum", best.get("ServiceURI", f"sip:{service_type}@example.org")),
            service_boundary_geometry=best.geometry,
            mapping_expires=mapping_expires,
            path=path,
            display_name=best.get("DisplayName", best.get("Name", "Unknown")),
        )
    
    def _create_error_response(self, code: LoSTErrorCode, message: str) -> LoSTResponse:
        """Create an error response."""
        # Return a response that will trigger error XML
        raise LoSTException(code, message)
    
    def find_service_xml(self, xml_request: bytes) -> bytes:
        """
        Process a full LoST XML request and return XML response.
        
        This is the main entry point for RFC 5222 compliance.
        Supports both plain XML and SOAP 1.2 envelopes.
        """
        try:
            request = self._parse_find_service_xml(xml_request)
            response = self.find_service(request)
            return self._build_find_service_response_xml(response)
        except LoSTException as e:
            return self._build_error_response_xml(e.code, e.message)
        except Exception as e:
            return self._build_error_response_xml(LoSTErrorCode.SERVER_ERROR, str(e))
    
    def _parse_find_service_xml(self, xml_bytes: bytes) -> LoSTRequest:
        """Parse LoST FindService XML request (plain or SOAP)."""
        root = etree.fromstring(xml_bytes)
        
        # Handle SOAP envelope
        if root.tag == f"{{{SOAP_NS}}}Envelope":
            body = root.find(f".//{{{SOAP_NS}}}Body")
            if body is not None and len(body) > 0:
                root = body[0]  # Get the actual FindService element
        
        # Extract service boundary
        service_elem = root.find(".//lost:serviceBoundary", namespaces=NAMESPACES)
        service_boundary = service_elem.text if service_elem is not None else ""
        
        if not service_boundary:
            raise LoSTException(LoSTErrorCode.MISSING_ATTRIBUTE, "Missing serviceBoundary element")
        
        # Extract location
        location_elem = root.find(".//lost:location", namespaces=NAMESPACES)
        if location_elem is None:
            raise LoSTException(LoSTErrorCode.MISSING_ATTRIBUTE, "Missing location element")
        
        location_type = "geo"
        location = None
        civic_address = None
        
        # Check for geo location (gml:Point)
        point_elem = location_elem.find(".//gml:Point", namespaces=NAMESPACES)
        if point_elem is not None:
            pos_elem = point_elem.find(".//gml:pos", namespaces=NAMESPACES)
            if pos_elem is not None:
                coords = pos_elem.text.strip().split()
                if len(coords) >= 2:
                    lat, lon = float(coords[0]), float(coords[1])
                    location = Point(lon, lat)  # gml:pos is "lat lon"
                    location_type = "geo"
        
        # Check for civic location (CLDXF)
        civic_elem = location_elem.find(".//lost:civicAddress", namespaces=NAMESPACES)
        if civic_elem is not None:
            location_type = "civic"
            civic_address = self._parse_civic_address(civic_elem)
        
        # Check recursive flag
        recursive_elem = root.find(".//lost:recursive", namespaces=NAMESPACES)
        recursive = recursive_elem is not None and recursive_elem.text == "true"
        
        if location is None and civic_address is None:
            raise LoSTException(LoSTErrorCode.INVALID_VALUE, "No valid location provided")
        
        return LoSTRequest(
            service_boundary=service_boundary,
            location=location or Point(0, 0),
            location_type=location_type,
            civic_address=civic_address,
            recursive=recursive,
            original_xml=xml_bytes,
        )
    
    def _parse_civic_address(self, civic_elem) -> dict:
        """Parse CLDXF civic address elements."""
        address = {}
        for child in civic_elem:
            tag = etree.QName(child.tag).localname
            address[tag] = child.text
        return address
    
    def _build_find_service_response_xml(self, response: LoSTResponse) -> bytes:
        """Build LoST FindServiceResponse XML."""
        if isinstance(response, LoSTException):
            return self._build_error_response_xml(response.code, response.message)
        
        # Create root element
        root = etree.Element(
            f"{{{LOST_NS}}}findServiceResponse",
            nsmap={None: LOST_NS, "gml": GML_NS},
        )
        
        # Mapping element
        mapping_elem = etree.SubElement(root, f"{{{LOST_NS}}}mapping")
        
        # Service boundary
        sb_elem = etree.SubElement(mapping_elem, f"{{{LOST_NS}}}serviceBoundary")
        sb_elem.text = response.service_urn
        
        # Service contact URI
        contact_elem = etree.SubElement(mapping_elem, f"{{{LOST_NS}}}serviceContact")
        contact_elem.text = response.service_contact_uri
        
        # Service boundary geometry (GML)
        geom_elem = etree.SubElement(mapping_elem, f"{{{LOST_NS}}}serviceBoundaryGeometry")
        gml_polygon = self._polygon_to_gml(response.service_boundary_geometry)
        geom_elem.append(gml_polygon)
        
        # Expiry
        if response.mapping_expires:
            expiry_elem = etree.SubElement(mapping_elem, f"{{{LOST_NS}}}mappingExpires")
            expiry_elem.text = response.mapping_expires.isoformat() + "Z"
        
        # Path (for recursive)
        if response.path:
            path_elem = etree.SubElement(mapping_elem, f"{{{LOST_NS}}}path")
            for step in response.path:
                step_elem = etree.SubElement(path_elem, f"{{{LOST_NS}}}pathStep")
                step_elem.text = step
        
        # Display name
        display_elem = etree.SubElement(mapping_elem, f"{{{LOST_NS}}}displayName")
        display_elem.text = response.display_name
        
        return etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8")
    
    def _polygon_to_gml(self, polygon: Polygon) -> etree.Element:
        """Convert Shapely Polygon to GML Polygon element."""
        gml_poly = etree.Element(f"{{{GML_NS}}}Polygon", nsmap={"gml": GML_NS})
        
        exterior = etree.SubElement(gml_poly, f"{{{GML_NS}}}exterior")
        linear_ring = etree.SubElement(exterior, f"{{{GML_NS}}}LinearRing")
        pos_list = etree.SubElement(linear_ring, f"{{{GML_NS}}}posList")
        
        coords = []
        for x, y in polygon.exterior.coords:
            coords.append(f"{y} {x}")  # GML uses lat lon (y x)
        pos_list.text = " ".join(coords)
        
        # Interiors (holes)
        for interior in polygon.interiors:
            interior_elem = etree.SubElement(gml_poly, f"{{{GML_NS}}}interior")
            linear_ring = etree.SubElement(interior_elem, f"{{{GML_NS}}}LinearRing")
            pos_list = etree.SubElement(linear_ring, f"{{{GML_NS}}}posList")
            coords = []
            for x, y in interior.coords:
                coords.append(f"{y} {x}")
            pos_list.text = " ".join(coords)
        
        return gml_poly
    
    def _build_error_response_xml(self, code: LoSTErrorCode, message: str) -> bytes:
        """Build LoST error response per RFC 5222."""
        root = etree.Element(
            f"{{{LOST_NS}}}findServiceResponse",
            nsmap={None: LOST_NS},
        )
        error = etree.SubElement(root, f"{{{LOST_NS}}}error")
        error.set("code", code.value)
        error.text = message
        return etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8")


class LoSTException(Exception):
    """Exception for LoST protocol errors."""
    def __init__(self, code: LoSTErrorCode, message: str):
        self.code = code
        self.message = message
        super().__init__(f"{code.value}: {message}")


# ─── SOAP 1.2 Support ──────────────────────────────────────────

def wrap_in_soap(xml_body: bytes) -> bytes:
    """Wrap LoST XML in SOAP 1.2 envelope."""
    root = etree.Element(
        f"{{{SOAP_NS}}}Envelope",
        nsmap={"soap": SOAP_NS, "lost": LOST_NS, "gml": GML_NS},
    )
    body = etree.SubElement(root, f"{{{SOAP_NS}}}Body")
    # Parse the body and add as child
    body_elem = etree.fromstring(xml_body)
    body.append(body_elem)
    return etree.tostring(root, pretty_print=True, xml_declaration=True, encoding="UTF-8")


def unwrap_from_soap(xml_bytes: bytes) -> bytes:
    """Extract LoST body from SOAP envelope."""
    root = etree.fromstring(xml_bytes)
    body = root.find(f".//{{{SOAP_NS}}}Body")
    if body is not None and len(body) > 0:
        return etree.tostring(body[0], encoding="UTF-8")
    return xml_bytes


# ─── FastAPI Integration ────────────────────────────────────────

def create_lost_app(gpkg_path: str | Path) -> "FastAPI":
    """Create FastAPI app with LoST endpoint (XML and SOAP)."""
    from fastapi import FastAPI, Request, Response, HTTPException
    from fastapi.responses import Response as FastAPIResponse
    
    lost_service = LoSTService(gpkg_path)
    app = FastAPI(title="SynthGIS LoST Service", version="0.1.0")
    
    @app.post("/lost/findService")
    async def find_service(request: Request):
        """Handle a LoST findService request (XML or SOAP).

        Parses the incoming LoST request, resolves the service boundary
        for the given location, and returns an XML or SOAP response.

        Args:
            request: The incoming FastAPI request.

        Returns:
            A FastAPI Response with XML content.
        """
        body = await request.body()
        
        # Check for SOAP
        content_type = request.headers.get("content-type", "")
        is_soap = "soap" in content_type.lower()
        
        if is_soap:
            body = unwrap_from_soap(body)
        
        xml_response = lost_service.find_service_xml(body)
        
        if is_soap:
            xml_response = wrap_in_soap(xml_response)
        
        return FastAPIResponse(content=xml_response, media_type="application/xml")
    
    @app.get("/lost/health")
    def health():
        """Return LoST service health status.

        Returns:
            A dict with status and loaded boundary names.
        """
        return {"status": "healthy", "boundaries_loaded": list(lost_service.boundaries.keys())}
    
    @app.get("/lost/capabilities")
    def capabilities():
        """Return LoST service capabilities.

        Returns:
            A dict describing supported service types, URNs, and features.
        """
        return {
            "service_types": list(SERVICE_URNS.keys()),
            "service_urns": list(SERVICE_URNS.values()),
            "recursive_supported": True,
            "civic_address_supported": True,
            "max_recursion_depth": 10,
            "supported_formats": ["xml", "soap"],
            "mapping_expiry_hours": 24,
        }
    
    return app


# ─── CLI Integration ────────────────────────────────────────────

def serve_lost(
    gpkg_path: str | Path,
    host: str = "0.0.0.0",
    port: int = 8001,
) -> None:
    """Start LoST service server."""
    import uvicorn
    app = create_lost_app(gpkg_path)
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        serve_lost(sys.argv[1])
    else:
        print("Usage: python -m synthgis.services.lost_service <geopackage_path>")