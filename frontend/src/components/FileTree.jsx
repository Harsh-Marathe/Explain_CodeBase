import React, { useState } from 'react';

// Single Node Component (renders either a file or folder recursively)
const FileTreeNode = ({ node, activePath, onSelectFile, depth = 0 }) => {
  const [isOpen, setIsOpen] = useState(depth === 0); // Open top-level folders by default

  const isFolder = node.type === 'folder';
  const isActive = activePath === node.path;
  const paddingLeft = `${depth * 14}px`;

  const handleToggle = () => {
    if (isFolder) {
      setIsOpen(!isOpen);
    } else {
      onSelectFile(node.path);
    }
  };

  return (
    <div className="tree-node">
      <div 
        className={`tree-row ${isActive ? 'active' : ''}`}
        onClick={handleToggle}
        style={{ paddingLeft }}
      >
        <span className="tree-icon">
          {isFolder ? (
            isOpen ? (
              // Open Folder SVG
              <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#a78bfa" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z" />
                <path d="M2 10h20" />
              </svg>
            ) : (
              // Closed Folder SVG
              <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#818cf8" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
                <path d="M20 20a2 2 0 0 0 2-2V8a2 2 0 0 0-2-2h-7.9a2 2 0 0 1-1.69-.9L9.6 3.9A2 2 0 0 0 7.93 3H4a2 2 0 0 0-2 2v13a2 2 0 0 0 2 2Z" />
              </svg>
            )
          ) : (
            // File SVG
            <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="#cbd5e1" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M15 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V7Z" />
              <path d="M14 2v4a2 2 0 0 0 2 2h4" />
              <path d="M10 9H8" />
              <path d="M16 13H8" />
              <path d="M16 17H8" />
            </svg>
          )}
        </span>
        <span className="tree-label" title={node.name}>
          {node.name}
        </span>
      </div>

      {isFolder && isOpen && node.children && (
        <div className="tree-children">
          {node.children.map((child) => (
            <FileTreeNode
              key={child.path}
              node={child}
              activePath={activePath}
              onSelectFile={onSelectFile}
              depth={depth + 1}
            />
          ))}
        </div>
      )}
    </div>
  );
};

// Main FileTree wrapper
const FileTree = ({ tree, activePath, onSelectFile }) => {
  if (!tree || tree.length === 0) {
    return <div style={{ color: '#64748b', fontSize: '0.9rem' }}>No code files found.</div>;
  }

  return (
    <div className="file-tree">
      {tree.map((node) => (
        <FileTreeNode
          key={node.path}
          node={node}
          activePath={activePath}
          onSelectFile={onSelectFile}
        />
      ))}
    </div>
  );
};

export default FileTree;
