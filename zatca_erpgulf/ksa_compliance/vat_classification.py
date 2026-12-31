"""Static KSA VAT labels/reasons shared by component proof and XML emission.

Source: ZATCA XML Implementation Standard v1.2, section11.2.4. This registry
does not determine whether an actual supply qualifies for an exemption.
"""

from types import MappingProxyType

CATEGORIES = MappingProxyType({'Standard': 'S', 'Zero Rated': 'Z', 'Exempted': 'E',
    'Services outside scope of tax / Not subject to VAT': 'O'})
EXEMPTION_REASONS = MappingProxyType({
    'VATEX-SA-29': 'Financial services mentioned in Article 29 of the VAT Regulations',
    'VATEX-SA-29-7': 'Life insurance services mentioned in Article 29 of the VAT Regulations',
    'VATEX-SA-30': 'Real estate transactions mentioned in Article 30 of the VAT Regulations',
    'VATEX-SA-32': 'Export of goods',
    'VATEX-SA-33': 'Export of services',
    'VATEX-SA-34-1': 'The international transport of Goods',
    'VATEX-SA-34-2': 'International transport of passengers',
    'VATEX-SA-34-3': 'Services directly connected and incidental to a Supply of international passenger transport',
    'VATEX-SA-34-4': 'Supply of a qualifying means of transport',
    'VATEX-SA-34-5': 'Any services relating to Goods or passenger transportation, as defined in article twenty five of these Regulations',
    'VATEX-SA-35': 'Medicines and medical equipment',
    'VATEX-SA-36': 'Qualifying metals',
    'VATEX-SA-EDU': 'Private education to citizen',
    'VATEX-SA-HEA': 'Private healthcare to citizen',
    'VATEX-SA-MLTRY': 'Supply of qualified military goods',
    'VATEX-SA-OOS': '',
})
REASON_CATEGORIES = MappingProxyType({
    code: 'O' if code == 'VATEX-SA-OOS' else
        'E' if code in ('VATEX-SA-29', 'VATEX-SA-29-7', 'VATEX-SA-30') else 'Z'
    for code in EXEMPTION_REASONS
})
